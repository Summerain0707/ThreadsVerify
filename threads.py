import json
from typing import Dict

import jmespath
from parsel import Selector
from nested_lookup import nested_lookup
from playwright.sync_api import sync_playwright


def parse_thread(data: Dict) -> Dict:
    """Parse Threads post JSON dataset for the most important fields"""
    result = jmespath.search(
        """{
        text: post.caption.text,
        code: post.code,
        username: post.user.username,
        like_count: post.like_count,
        reply_count: view_replies_cta_string
    }""",
        data,
    )

    # 處理 reply_count
    raw_reply = result.get("reply_count")
    if raw_reply and isinstance(raw_reply, str):
        first_part = raw_reply.split(" ")[0]
        result["reply_count"] = int(first_part) if first_part.isdigit() else 0
    elif not raw_reply:
        result["reply_count"] = 0

    return result


def parse_thread_items(thread_items: list) -> list:
    """將 thread_items 列表轉為合併後的 thread 清單，處理含圖片的多條目留言"""
    threads = []
    for thread in thread_items:
        candidates = [parse_thread(t) for t in thread]
        best = max(candidates, key=lambda x: x.get("like_count") or 0)
        best["text"] = next((c["text"] for c in candidates if c.get("text")), None)
        threads.append(best)
    return threads


def scrape_thread(url: str) -> dict:
    """Scrape Threads post and replies from a given URL"""
    # 去除 query string（如 ?hl=zh-tw），再取出 code
    url_clean = url.split("?")[0].rstrip("/")
    target_code = url_clean.split("/post/")[-1].split("/")[0]

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={"width": 1920, "height": 1080})
        page = context.new_page()

        page.goto(url)
        page.wait_for_selector("[data-pressable-container=true]")

        selector = Selector(page.content())
        hidden_datasets = selector.css('script[type="application/json"][data-sjs]::text').getall()

        for hidden_dataset in hidden_datasets:
            if '"ScheduledServerJS"' not in hidden_dataset:
                continue
            if "thread_items" not in hidden_dataset:
                continue
            data = json.loads(hidden_dataset)
            thread_items = nested_lookup("thread_items", data)
            if not thread_items:
                continue

            threads = parse_thread_items(thread_items)

            # 用 code 找到真正對應 URL 的主文位置
            main_index = next(
                (i for i, t in enumerate(threads) if t.get("code") == target_code),
                None,
            )
            if main_index is None:
                continue

            main_post = threads[main_index]
            # 主文之後的才是回覆，之前的是上層串文，一律排除
            replies = threads[main_index + 1:]

            # 依按讚數排序，取前五篇留言
            top_5_replies = sorted(replies, key=lambda x: x.get("like_count") or 0, reverse=True)[:5]

            result = {
                "post": {
                    "text": main_post.get("text"),
                    "like_count": main_post.get("like_count"),
                },
                "top_replies": [
                    {
                        "text": r.get("text"),
                        "like_count": r.get("like_count"),
                    }
                    for r in top_5_replies
                ],
            }

            # 存入 JSON 檔
            output_path = "output.json"
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)

            print(f"結果已儲存至 {output_path}")
            return result

        raise ValueError("could not find thread data in page")


if __name__ == "__main__":
    scrape_thread("https://www.threads.com/@hyccc.11/post/DW1Yr_1k7oK?hl=zh-tw")