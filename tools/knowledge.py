"""Maintain the review-gated public knowledge library.

Examples:
  python -m tools.knowledge add https://example.org/article --title "Article" --publisher "Example"
  python -m tools.knowledge list --status pending
  python -m tools.knowledge review 1 approved --note "Checked against independent sources"
  python -m tools.knowledge search "accessible data analysis"

Adding only queues a source. A human must inspect it and explicitly approve it before
learner-facing retrieval can use its text. Do not approve practitioner opinions as facts.
"""
import argparse
from core.knowledge import KnowledgeBase


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="Fetch public HTML/text into the pending-review queue")
    add.add_argument("urls", nargs="+", help="One or more public page URLs; pages are fetched individually")
    add.add_argument("--render", action="store_true", help="Use headless Chromium for JavaScript-rendered pages (public pages only)")
    add.add_argument("--title", default=None)
    add.add_argument("--publisher", default="")
    add.add_argument("--published-at", default="")
    add.add_argument("--type", dest="source_type", choices=("official", "research", "practitioner", "news", "other", "unspecified"), default="unspecified")
    ls = sub.add_parser("list", help="List queued/reviewed source metadata")
    show = sub.add_parser("show", help="Inspect a fetched source's extracted text before review")
    show.add_argument("id", type=int)
    ls.add_argument("--status", choices=("pending", "approved", "rejected"))
    review = sub.add_parser("review", help="Approve, reject, or return a document to pending")
    review.add_argument("id", type=int)
    review.add_argument("status", choices=("approved", "rejected", "pending"))
    review.add_argument("--note", default="")
    search = sub.add_parser("search", help="Search only approved material")
    search.add_argument("query")
    args = p.parse_args()
    kb = KnowledgeBase()
    if args.cmd == "add":
        for url in args.urls[:25]:
            try:
                doc_id = kb.add_url(url, args.title, args.publisher, args.published_at, args.source_type, render=args.render)
                print(f"Queued document {doc_id} as pending: {url}")
            except (ValueError, OSError) as exc:
                print(f"Skipped {url}: {exc}")
        if len(args.urls) > 25:
            print("Only the first 25 URLs were processed; split larger batches to keep review manageable.")
    elif args.cmd == "list":
        for d in kb.list_documents(args.status):
            print(f"{d['id']} [{d['status']}] {d['title']} | {d['publisher']} ({d['source_type']}) | {d['fetch_method']} | {d['url']} | fetched {d['fetched_at']}")
            if d["reviewer_note"]:
                print(f"  review note: {d['reviewer_note']}")
    elif args.cmd == "show":
        doc = next((d for d in kb.list_documents() if d["id"] == args.id), None)
        if not doc:
            p.error(f"No document with id {args.id}")
        print(f"{doc['title']} — {doc['publisher']} ({doc['source_type']}; {doc['fetch_method']})\n{doc['url']}\nStatus: {doc['status']} | fetched: {doc['fetched_at']}\nReview note: {doc['reviewer_note']}\n\n{doc['text']}")
    elif args.cmd == "review":
        kb.set_status(args.id, args.status, args.note)
        print(f"Document {args.id}: {args.status}.")
    else:
        for hit in kb.retrieve(args.query):
            print(f"{hit['title']} — {hit['publisher']} | {hit['url']}\n{hit['excerpt']}\n")


if __name__ == "__main__":
    main()
