import argparse


def get_ru_header(year, date, issue_number, article_number):
    return f'''+++

categories="article"
outputs=["HTML", "JATS"]
date="{date}T00:{(30-article_number):02d}:00+03:00"
issue="{year}-{issue_number:02d}"
issue_name="{year} - №{issue_number:02d}"
number="{article_number:02d}"
file="https://static.nuclear-power-engineering.ru/articles/{year}/{issue_number:02d}/{article_number:02d}.pdf"
doi="https://doi.org/10.26583/npe.{year}.{issue_number}.{article_number:02d}"
udc=""
first_page=""
last_page=""
rubric = ""
rubric_name = ""
title=""
authors=[""]
tags=[""]

+++



### Ссылки


'''


def get_en_header(year, date, issue_number, article_number):
    return f'''+++

categories="article"
outputs=["HTML", "DOI"]
date="{date}T00:{(30-article_number):02d}:00+03:00"
issue="{year}-{issue_number:02d}"
issue_name="{year} - #{issue_number:02d}"
issue_id="{issue_number}"
number="{article_number:02d}"
file="https://static.nuclear-power-engineering.ru/articles/{year}/{issue_number:02d}/{article_number:02d}.pdf"
doi="https://doi.org/10.26583/npe.{year}.{issue_number}.{article_number:02d}"
udc=""
first_page=""
last_page=""
rubric=""
rubric_name=""
title=""
original_title=""
authors=[""]
tags=[""]

+++



### References


'''


def get_ru_path(year, issue_number, article_number):
    return f"content/article/{year}/{issue_number:02d}/{article_number:02d}.md"


def get_en_path(year, issue_number, article_number):
    return f"content_en/article/{year}/{issue_number:02d}/{article_number:02d}.md"


def write_string_to_file(filename, string):
    with open(filename, 'w') as file:
        file.write(string)


def main():
    parser = argparse.ArgumentParser(
        description="Scaffold article stubs for a new journal issue (RU + EN).")
    parser.add_argument("--year", type=int, required=True,
                        help="Issue year, e.g. 2026")
    parser.add_argument("--issue", type=int, required=True,
                        help="Issue number, e.g. 3")
    parser.add_argument("--date", required=True,
                        help="Date for article front matter, YYYY-MM-DD")
    parser.add_argument("--count", type=int, required=True,
                        help="Number of articles (not counting editor column)")
    parser.add_argument("--editor-column", action="store_true",
                        help="Also create 00.md editor column stub")
    args = parser.parse_args()

    year = args.year
    date = args.date
    issue_number = args.issue
    # Make folder for the issue
    import os
    os.makedirs(f"content/article/{year}/{issue_number:02d}/", exist_ok=True)
    os.makedirs(f"content_en/article/{year}/{issue_number:02d}/", exist_ok=True)
    first_article = 0 if args.editor_column else 1
    for article in range(first_article, args.count + 1):
        ru_header = get_ru_header(year, date, issue_number, article)
        en_header = get_en_header(year, date, issue_number, article)
        if article == 0:
            # Editor column: no DOI, excluded from XML exports
            ru_header = ru_header.replace('outputs=["HTML", "JATS"]\n', '')
        print(get_ru_path(year, issue_number, article))
        write_string_to_file(
            get_ru_path(year, issue_number, article), ru_header)
        print(get_en_path(year, issue_number, article))
        write_string_to_file(
            get_en_path(year, issue_number, article), en_header)


if __name__ == '__main__':
    main()
