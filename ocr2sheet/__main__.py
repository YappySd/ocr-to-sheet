"""Командний рядок: python -m ocr2sheet run ПАПКА -o результат.xlsx"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

from .config import ConfigError, load_config
from .export import build_sheets, write_csv, write_excel, write_gsheet
from .pipeline import run
from .reader import read_file


def _cmd_run(args) -> int:
    config = load_config(args.config)
    folder = Path(args.input)
    if not folder.is_dir():
        print(f"Немає папки {folder}", file=sys.stderr)
        return 2
    out = Path(args.output)
    out_dir = out.parent
    cache = None if args.no_cache else out_dir / ".cache"
    started = time.perf_counter()
    results, docs = run(folder, config, cache=cache, review_dir=out_dir / "review",
                        workers=args.workers)
    if not results:
        print(f"У {folder} немає зображень чи PDF", file=sys.stderr)
        return 1
    sheets = build_sheets(results, docs, config, base=out_dir)
    write_excel(sheets, out)
    if args.csv:
        write_csv(sheets, out_dir / "csv")
    url = None
    if args.gsheet:
        url = write_gsheet(sheets, args.gsheet,
                           credentials=args.credentials or os.getenv("GOOGLE_CREDENTIALS"))

    took = time.perf_counter() - started
    print(f"Файлів: {len(results)}  (з кешу: {sum(r.cached for r in results)}), "
          f"сторінок: {sum(len(r.pages) for r in results)}, за {took:.1f} с")
    for t in config.templates:
        n = sum(1 for d in docs if d.template is t)
        if n:
            print(f"  {t.title}: {n}")
    unknown = sum(1 for d in docs if d.template is None)
    if unknown:
        print(f"  Тип не визначено: {unknown}")
    review = [d for d in docs if d.needs_review]
    issues = sum(len(d.issues) for d in docs)
    print(f"Без зауважень: {len(docs) - len(review)} з {len(docs)}; "
          f"полів на перевірку: {issues}")
    for d in review:
        for i in d.issues:
            conf = f" [{i.conf:.0f}%]" if i.conf is not None else ""
            print(f"  ! {Path(d.source).name} стор.{i.page}: {i.where} «{i.value}» — {i.reason}{conf}")
    errors = [r for r in results if r.error]
    for r in errors:
        print(f"  ✗ {r.path.name}: {r.error}")
    print(f"Excel: {out}")
    if url:
        print(f"Google Таблиця: {url}")
    return 0


def _cmd_text(args) -> int:
    """Показує розпізнаний текст і впевненість — щоб писати й налагоджувати шаблони."""
    config = load_config(args.config)
    for page in read_file(Path(args.file), config.ocr):
        print(f"--- стор. {page.page_no} ({page.method}, впевненість {page.mean_conf:.0f}%, "
              f"поворот {page.angle}°)")
        if args.conf:
            line = []
            pos = 0
            for w in page.words:
                gap = page.text[pos:w.start]
                if "\n" in gap:
                    print(" ".join(line))
                    line = []
                mark = "" if w.conf >= config.min_confidence else f"⟨{w.conf:.0f}⟩"
                line.append(w.text + mark)
                pos = w.end
            print(" ".join(line))
        else:
            print(page.text)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ocr2sheet",
                                description="Дані зі скриншотів і PDF у таблицю Excel або Google Таблицю")
    p.add_argument("-c", "--config", default="config.yaml", help="налаштування й шаблони")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="обробити папку")
    r.add_argument("input", help="папка зі скриншотами, фото й PDF")
    r.add_argument("-o", "--output", default="out/result.xlsx")
    r.add_argument("--csv", action="store_true", help="ще й CSV на кожен аркуш")
    r.add_argument("--gsheet", metavar="ID", help="id Google Таблиці для вивантаження")
    r.add_argument("--credentials", help="JSON сервісного акаунта Google")
    r.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    r.add_argument("--no-cache", action="store_true", help="розпізнати все заново")
    r.set_defaults(func=_cmd_run)

    t = sub.add_parser("text", help="показати розпізнаний текст файлу")
    t.add_argument("file")
    t.add_argument("--conf", action="store_true", help="позначити слова з низькою впевненістю")
    t.set_defaults(func=_cmd_text)

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(message)s")
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"Помилка в налаштуваннях: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
