#!/usr/bin/env python3
"""Извлечение метаданных из PDF выпуска журнала «Извествия вузов. Ядерная энергетика».

Usage:
    python3 extract_issue_pdfs.py <папка_с_pdf_выпуска> [--out DIR]

На вход берётся папка, в которой лежат:
  - PDF статей выпуска (имена произвольные, обычно фамилия первого автора);
  - PDF оглавлений (Ogl_rus.pdf / Ogl_eng.pdf или похожие имена с "ogl");
  - опционально: PDF полного номера (для обложки и даты подписи в печать).

Создаёт в выходной папке (по умолчанию /tmp/npe-issue-<имя_папки>):
  toc_summary.json   — записи оглавлений: рубрика, страница, expect-номер статьи
  full_issue.json    — найден ли PDF полного номера (кандидаты)
  NN_Surname/        — по папке на статью, где NN — порядковый номер статьи:
    summary.json     — doi, udc, printed_first_page, printed_last_page, rubric,
                       authors_first_line, pdf, toc_page_ru/en (несовпадения помечены)
    ru_front.txt     — начало статьи: заголовок, УДК, DOI, авторы, аффилиация,
                       реферат, ключевые слова, «Для цитирования»
    refs_and_en.txt  — от списка литературы (RU) до конца файла:
                       русские ссылки, затем английский блок (Title, Abstract,
                       Keywords, References, Author с регалиями и email)
    full.txt         — весь текст PDF с маркерами страниц (fallback)

Метаданные нужно читать из текстовых файлов и переносить в репозиторий
вручную (моделью): скрипт только вырезает текст из PDF.
"""

import argparse
import json
import os
import re
import sys

import fitz

PAGE_SEP = "\n===== PAGE {n} =====\n"

# Заголовок списка литературы в русской части статьи (в PDF бывает
# «Литература», «Список литературы», «Ссылки» — в разных макетах по-разному)
RU_REFS_HEADING = re.compile(
    r"^\s*(ссылки|литература|список литературы|библиографический список)\s*:?\s*$",
    re.MULTILINE | re.IGNORECASE,
)
DOI_RE = re.compile(r"10\.26583/npe\.(\d{4})\.(\d{1,2})\.(\d{1,2})(?!\d)")
PRINTED_PAGE_RE = re.compile(r"^\d{1,4}$")


def is_toc_pdf(name):
    return "ogl" in name.lower() or "содерж" in name.lower()


def is_cover_pdf(name):
    """Обложка («Obl», «Обл») — не путать с оглавлением («Ogl»)."""
    low = name.lower()
    return ("obl" in low or "обл" in low) and "ogl" not in low


def is_editor_column(name):
    low = name.lower()
    return ("col_red" in low or "kol_red" in low or "кол_ред" in low
            or "redakt" in low or "ред" in low and "ogl" not in low and "obl" not in low)


def toc_lang(name):
    low = name.lower()
    if "eng" in low or "_en" in low:
        return "en"
    return "ru"


def printed_page_number(page_text):
    """Номер страницы, отпечатанный в шапке/колонтитуле: первая строка-число."""
    for line in page_text.split("\n")[:6]:
        s = line.strip()
        if PRINTED_PAGE_RE.match(s):
            return int(s)
    return None


def extract_doi(page1_text):
    """DOI статьи — со строки «DOI:» первой страницы, не из списка литературы."""
    for line in page1_text.split("\n"):
        if "DOI" in line.upper() and "10.26583" in line:
            m = DOI_RE.search(line.replace("\n", " "))
            if m:
                return "10.26583/npe.{}.{}.{}".format(*m.groups())
    m = DOI_RE.search(page1_text.replace("\n", " "))
    if m:
        return "10.26583/npe.{}.{}.{}".format(*m.groups())
    return None


def extract_udc(page1_text):
    """Строка УДК между «УДК» и «DOI» на первой странице."""
    flat = re.sub(r"\s+", " ", page1_text)
    i = flat.find("УДК")
    if i == -1:
        i = flat.find("UDC")
    if i == -1:
        return None
    j = flat.find("DOI", i)
    chunk = flat[i + 3 : j if j != -1 else i + 200]
    chunk = chunk.strip().lstrip(":").strip()
    return chunk or None


def parse_toc(pdf_path):
    """Разбор оглавления: записи (рубрика, страница) в порядке следования.

    В оглавлении рубрики — строки CAPS'ом, каждая статья заканчивается
    строкой с точками и номером страницы.
    """
    doc = fitz.open(pdf_path)
    text = "\n".join(p.get_text() for p in doc)
    entries = []
    current_rubric = None
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        m = re.search(r"\.{3,}\s*(\d{1,4})\s*\.?\s*$", line)
        if m:
            entries.append({"rubric": current_rubric, "page": int(m.group(1))})
            continue
        letters = re.sub(r"[^A-Za-zА-Яа-яЁё]", "", line)
        if letters.isupper() and len(letters) > 3:
            current_rubric = line
    return entries


def _find_print_date(text):
    """Дата подписи в печать из текста PDF или None.

    В журнале встречаются обе формулировки: «Подписано в печать»
    и «Подписан к печати» (выходные данные на второй странице обложки).
    """
    m = re.search(
        r"[Пп]одписан(?:о)?\s+(?:в\s+печать|к\s+печати)\s+(?:в\s+)?(\d{1,2})\.(\d{1,2})\.(\d{4})",
        text,
    )
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folder", help="папка с PDF выпуска")
    ap.add_argument("--out", default=None, help="выходная папка")
    args = ap.parse_args()

    src = os.path.expanduser(args.folder)
    if not os.path.isdir(src):
        sys.exit(f"Нет папки: {src}")
    out = args.out or os.path.join("/tmp", "npe-issue-" + os.path.basename(src.rstrip("/")))
    os.makedirs(out, exist_ok=True)

    pdfs = sorted(f for f in os.listdir(src) if f.lower().endswith(".pdf"))
    toc_files = [f for f in pdfs if is_toc_pdf(f)]
    cover_files = [f for f in pdfs if f not in toc_files and is_cover_pdf(f)]
    colred_files = [f for f in pdfs if f not in toc_files and f not in cover_files
                    and is_editor_column(f)]
    article_files = [f for f in pdfs
                     if f not in toc_files and f not in cover_files and f not in colred_files]

    # --- колонка редактора (текст в col_red.txt, в статьи не попадает) ---
    for f in colred_files:
        doc = fitz.open(os.path.join(src, f))
        text = ""
        for i, p in enumerate(doc):
            text += PAGE_SEP.format(n=i + 1) + p.get_text()
        with open(os.path.join(out, "col_red.txt"), "w") as fh:
            fh.write(text)

    # --- оглавления ---
    toc_summary = {}
    for f in toc_files:
        lang = toc_lang(f)
        doc = fitz.open(os.path.join(src, f))
        raw = "\n".join(p.get_text() for p in doc)
        with open(os.path.join(out, f"toc_{lang}.txt"), "w") as fh:
            fh.write(raw)
        toc_summary[lang] = parse_toc(os.path.join(src, f))
        # дубликат-заглушка рубрики не нужен: оставляем как распарсилось
    with open(os.path.join(out, "toc_summary.json"), "w") as fh:
        json.dump(toc_summary, fh, ensure_ascii=False, indent=1)

    # --- статьи: первичный проход (страница 1 каждой) ---
    infos = []
    for f in article_files:
        doc = fitz.open(os.path.join(src, f))
        page1 = doc[0].get_text()
        infos.append(
            {
                "pdf": f,
                "pages": len(doc),
                "printed_first": printed_page_number(page1),
                "doi": extract_doi(page1),
                "udc": extract_udc(page1),
            }
        )
    infos.sort(key=lambda x: (x["printed_first"] is None, x["printed_first"] or 0))

    # --- PDF полного номера: среди не-оглавлений это файлы без DOI на 1-й странице
    # (полный номер — сотни страниц, обложка без DOI). Ищем в нём дату подписи в печать.
    full_candidates = [i for i in infos if i["doi"] is None]
    full_issue = {"candidates": [], "cover": cover_files, "print_date": None}
    # дата подписи в печать: ищем в полном номере, обложке и оглавлениях
    for cand in full_candidates:
        doc = fitz.open(os.path.join(src, cand["pdf"]))
        if len(doc) < 20:
            continue  # короткий PDF без DOI — скорее всего обложка/приложение
        entry = {"pdf": cand["pdf"], "pages": len(doc)}
        full_issue["candidates"].append(entry)
        if full_issue["print_date"] is None:
            joined = " ".join(doc[i].get_text() for i in range(min(6, len(doc))))
            full_issue["print_date"] = _find_print_date(joined)
    for f in cover_files + toc_files:
        if full_issue["print_date"] is not None:
            break
        doc = fitz.open(os.path.join(src, f))
        joined = " ".join(p.get_text() for p in doc)
        full_issue["print_date"] = _find_print_date(joined)
    infos = [i for i in infos if i not in full_candidates]
    with open(os.path.join(out, "full_issue.json"), "w") as fh:
        json.dump(full_issue, fh, ensure_ascii=False, indent=1)

    toc_ru = toc_summary.get("ru", [])
    toc_en = toc_summary.get("en", [])

    for idx, info in enumerate(infos, start=1):
        info["number"] = f"{idx:02d}"
        doc = fitz.open(os.path.join(src, info["pdf"]))
        page_texts = [p.get_text() for p in doc]

        # рубрика по совпадению печатной первой страницы с оглавлением
        info["toc_page_ru"] = next(
            (e["page"] for e in toc_ru if e["page"] == info["printed_first"]), None
        )
        info["toc_page_en"] = next(
            (e["page"] for e in toc_en if e["page"] == info["printed_first"]), None
        )
        info["rubric_ru"] = next(
            (e["rubric"] for e in toc_ru if e["page"] == info["printed_first"]), None
        )
        info["rubric_en"] = next(
            (e["rubric"] for e in toc_en if e["page"] == info["printed_first"]), None
        )

        first_author_line = next(
            (
                l.strip()
                for l in page_texts[0].split("\n")
                if re.search(r"[А-ЯЁ]\.[А-ЯЁ]\.", l) or re.search(r"[A-Z][a-z]+ [A-Z]\.", l)
            ),
            None,
        )
        info["first_author_line"] = first_author_line

        slug = re.sub(r"\.pdf$", "", info["pdf"], flags=re.I)
        adir = os.path.join(out, f"{info['number']}_{slug}")
        os.makedirs(adir, exist_ok=True)

        # ru_front.txt: страница 1 .. первая страница с «Для цитирования»
        # (в английском блоке будет «For citation» — до неё не доходим)
        last_front = 0
        for i, t in enumerate(page_texts):
            if "Для цитирования" in t or "For citation" in t:
                last_front = i
                break
        front_pages = page_texts[: last_front + 1] if last_front else page_texts[:1]
        front = ""
        for i, t in enumerate(front_pages):
            front += PAGE_SEP.format(n=i + 1) + t
        with open(os.path.join(adir, "ru_front.txt"), "w") as fh:
            fh.write(front)

        # refs_and_en.txt: от заголовка списка литературы (RU) до конца
        refs_start = None
        for i, t in enumerate(page_texts):
            if RU_REFS_HEADING.search(t) and i > 0:
                refs_start = i
                break
        if refs_start is None:
            # fallback: страница с русскими ссылками обычно ближе к концу
            refs_start = max(0, len(page_texts) - 3)
        refs = ""
        for i in range(refs_start, len(page_texts)):
            refs += PAGE_SEP.format(n=i + 1) + page_texts[i]
        with open(os.path.join(adir, "refs_and_en.txt"), "w") as fh:
            fh.write(refs)

        # full.txt: всё
        full = ""
        for i, t in enumerate(page_texts):
            full += PAGE_SEP.format(n=i + 1) + t
        with open(os.path.join(adir, "full.txt"), "w") as fh:
            fh.write(full)

        info["dir"] = adir
        with open(os.path.join(adir, "summary.json"), "w") as fh:
            json.dump(info, fh, ensure_ascii=False, indent=1)

    # --- сводка в консоль ---
    print(f"Источник: {src}")
    print(f"Выход: {out}")
    print(f"Оглавления: {', '.join(toc_files) if toc_files else 'НЕ НАЙДЕНЫ'}")
    print(f"Статей: {len(infos)}\n")
    header = f"{'№':3s} {'PDF':22s} {'стр.':5s} {'DOI':28s} рубрика (RU оглавл.)"
    print(header)
    for info in infos:
        flags = []
        if info["doi"] is None:
            flags.append("НЕТ DOI!")
        if info["printed_first"] is None:
            flags.append("НЕТ НОМЕРА СТРАНИЦЫ!")
        if info["toc_page_en"] is None and toc_en:
            flags.append("нет в EN оглавлении по этой странице")
        rub = info["rubric_ru"] or "?"
        print(
            f"{info['number']:3s} {info['pdf']:22s} "
            f"{str(info['printed_first']):5s} {str(info['doi']):28s} {rub[:40]}"
            + ("  <-- " + "; ".join(flags) if flags else "")
        )
    print(
        "\nДалее: читай summary.json + ru_front.txt + refs_and_en.txt каждой статьи\n"
        "и переноси метаданные в content/ и content_en/ (см. SKILL.md)."
    )
    if full_issue["candidates"]:
        for c in full_issue["candidates"]:
            print(f"Кандидат в полный номер: {c['pdf']} ({c['pages']} стр.)")
    elif full_issue["cover"]:
        print(f"Обложка: {', '.join(full_issue['cover'])} (полного номера в папке нет)")
    else:
        print("PDF полного номера и обложка не найдены.")
    if full_issue["print_date"]:
        print(f"Дата подписи в печать: {full_issue['print_date']}")
    else:
        print("Дата подписи в печать не найдена в PDF выпуска.")


if __name__ == "__main__":
    main()
