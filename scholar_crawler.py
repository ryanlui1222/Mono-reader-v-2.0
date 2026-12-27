import traceback
import aiohttp
import os
import re
import requests
import cloudscraper
import base64
import libsql_client
import urllib.parse
import feedparser
from datetime import datetime, date, timedelta
import calendar
import unicodedata
from urllib.parse import urljoin, urlsplit, parse_qs
from bs4 import BeautifulSoup
from PIL import Image  # 🌟 新增：用於圖片壓縮
import io              # 🌟 新增：用於記憶體緩衝區

# ==========================================
# 1. 取得環境變數
# ==========================================
TURSO_DATABASE_URL = os.getenv("TURSO_DATABASE_URL")
TURSO_TOKEN = os.getenv("TURSO_AUTH_TOKEN") or os.getenv("TURSO_TOKEN")
GOOGLE_BOOKS_API_KEY = os.getenv("GOOGLE_BOOKS_API_KEY")  # 🌟 新增：讀取 Google API 金鑰

# ==========================================
# 🛡️ 安全圖片下載器 (支援 Pillow 智慧壓縮與 Base64)
# ==========================================
def get_secure_image_base64(img_url, source=""):
    if not img_url: return ""
    if str(img_url).startswith("data:image"): return img_url
    try:
        scraper = cloudscraper.create_scraper(browser={'browser': 'chrome', 'platform': 'windows', 'desktop': True})
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36"}
        if source == "douban": headers["Referer"] = "https://book.douban.com/"
            
        res = scraper.get(img_url, headers=headers, timeout=10)
        if res.status_code == 200 and len(res.content) > 500:
            # 🌟 圖片瘦身手術同步實裝
            try:
                img = Image.open(io.BytesIO(res.content))
                if img.mode in ("RGBA", "P"): 
                    img = img.convert("RGB")
                img.thumbnail((300, 450)) # 限制最大長寬
                buffer = io.BytesIO()
                img.save(buffer, format="JPEG", quality=75, optimize=True)
                compressed_content = buffer.getvalue()
                return f"data:image/jpeg;base64,{base64.b64encode(compressed_content).decode('utf-8')}"
            except Exception as e:
                print(f"圖片壓縮失敗，退回原圖: {e}")
                content_type = res.headers.get('Content-Type', 'image/jpeg')
                return f"data:{content_type};base64,{base64.b64encode(res.content).decode('utf-8')}"
    except: pass
    return img_url

# ==========================================
# 🌟 智慧封面搜尋引擎 (支援語系分流與 Syndetics)
# ==========================================
def get_best_cover(isbn, title, author, publisher):
    headers = {"User-Agent": "Mozilla/5.0"}
    clean_isbn = re.sub(r'[^0-9X]', '', str(isbn).upper()) if isbn else ""

    # --- 1. 日文與華文出版品分流 ---
    if clean_isbn:
        if clean_isbn.startswith("9784") or clean_isbn.startswith("9794"):
            try:
                res = requests.get(f"https://api.openbd.jp/v1/get?isbn={clean_isbn}", timeout=5).json()
                if res and res[0] and res[0].get("summary", {}).get("cover"):
                    return get_secure_image_base64(res[0]["summary"]["cover"], "openbd")
            except: pass
            return get_secure_image_base64(f"https://www.hanmoto.com/bd/img/{clean_isbn}.jpg", "hanmoto")
            
        elif clean_isbn.startswith("9787") or clean_isbn.startswith("978957") or clean_isbn.startswith("978986") or clean_isbn.startswith("978626"):
            try:
                scraper = cloudscraper.create_scraper(browser={'browser': 'chrome', 'platform': 'windows', 'desktop': True})
                res = scraper.get(f"https://book.douban.com/isbn/{clean_isbn}/", headers={"User-Agent": "Mozilla/5.0"}, timeout=10)
                if res.status_code == 200:
                    soup = BeautifulSoup(res.text, "html.parser")
                    mainpic = soup.find("div", id="mainpic")
                    if mainpic and mainpic.find("img"):
                        return get_secure_image_base64(mainpic.find("img").get("src", "").replace("/s/public/", "/l/public/"), "douban")
            except: pass

    # --- 2. 歐美出版品：Syndetics 優先 ---
    if clean_isbn:
        syndetics_url = f"https://syndetics.com/index.aspx?isbn={clean_isbn}/lc.jpg&client=test"
        try:
            res = requests.get(syndetics_url, headers=headers, timeout=5)
            if res.status_code == 200 and len(res.content) > 100:
                return syndetics_url
        except: pass
    
    # --- 3. MIT Press 專屬 CDN ---
    if publisher == "MIT Press" and clean_isbn:
        img_url = f"https://mit-press-new-us.imgix.net/covers/{clean_isbn}.jpg"
        try:
            if requests.head(img_url, headers=headers, timeout=5).status_code == 200:
                return img_url
        except: pass

    # --- 4. Google Books (精準搜尋與降噪盲搜，同步 403 破解) ---
    google_headers = {"X-Forwarded-For": "168.95.1.1"} # 🌟 台灣 IP 偽裝
    
    if clean_isbn:
        try:
            # 🌟 加入 country=TW
            url = f"https://www.googleapis.com/books/v1/volumes?q=isbn:{clean_isbn}&country=TW"
            if GOOGLE_BOOKS_API_KEY: url += f"&key={GOOGLE_BOOKS_API_KEY}"
            res = requests.get(url, headers=google_headers, timeout=5).json()
            
            if "items" in res and len(res["items"]) > 0:
                img = res["items"][0].get("volumeInfo", {}).get("imageLinks", {}).get("thumbnail")
                if img: return get_secure_image_base64(img.replace("http://", "https://"), "google")
            else:
                # 🌟 如果嚴格標籤搜不到，啟動寬鬆數字盲搜兜底
                url_loose = f"https://www.googleapis.com/books/v1/volumes?q={clean_isbn}&country=TW"
                if GOOGLE_BOOKS_API_KEY: url_loose += f"&key={GOOGLE_BOOKS_API_KEY}"
                res_loose = requests.get(url_loose, headers=google_headers, timeout=5).json()
                if "items" in res_loose and len(res_loose["items"]) > 0:
                    img = res_loose["items"][0].get("volumeInfo", {}).get("imageLinks", {}).get("thumbnail")
                    if img: return get_secure_image_base64(img.replace("http://", "https://"), "google")
        except: pass

    try:
        short_title = re.sub(r'[^a-zA-Z0-9\s]', '', title.split(':')[0].strip())
        query = urllib.parse.quote(f"{short_title} {author.split(',')[0]}")
        # 🌟 書名盲搜同樣加入 country=TW 與標頭
        url = f"https://www.googleapis.com/books/v1/volumes?q={query}&country=TW"
        if GOOGLE_BOOKS_API_KEY: url += f"&key={GOOGLE_BOOKS_API_KEY}"
        res = requests.get(url, headers=google_headers, timeout=5).json()
        if "items" in res and len(res["items"]) > 0:
            img = res["items"][0].get("volumeInfo", {}).get("imageLinks", {}).get("thumbnail")
            if img: return get_secure_image_base64(img.replace("http://", "https://"), "google")
    except: pass

    # --- 5. Open Library (最終備用) ---
    if clean_isbn:
        try:
            if requests.get(f"https://openlibrary.org/api/books?bibkeys=ISBN:{clean_isbn}&format=json", timeout=5).json():
                return f"https://covers.openlibrary.org/b/isbn/{clean_isbn}-L.jpg"
        except: pass

    return ""

# ==========================================
# 3. 爬蟲核心與資料庫寫入
# ==========================================
def fetch_from_crossref(member_id, publisher_name):
    print(f"🔍 [Crossref] 正在擷取 {publisher_name}...")
    url = f"https://api.crossref.org/members/{member_id}/works"
    params = {"filter": BOOK_TYPES + ",until-pub-date:" + shift_month(datetime.now(HK).date(), 3).isoformat(), "sort": "published", "order": "desc", "rows": 30}
    headers = {"User-Agent": "BiblioappCloud/1.0"}
    
    try:
        res = requests.get(url, params=params, headers=headers, timeout=15)
        items = res.json().get("message", {}).get("items", [])
        
        def get_sort_date(item):
            date_obj = item.get("issued") or item.get("published-print") or item.get("published-online") or {}
            parts = date_obj.get("date-parts", [[0]])[0]
            year = parts[0] if len(parts) > 0 and parts[0] else 0
            month = parts[1] if len(parts) > 1 and parts[1] else 1
            return (year, month)

        items.sort(key=get_sort_date, reverse=True)
        
        records = []
        for item in items[:20]:
            title = item.get("title", ["未命名書籍"])[0]
            authors_list = item.get('author') or item.get('editor') or []
            author = ", ".join([f"{a.get('given', '')} {a.get('family', '')}".strip() for a in authors_list]) or publisher_name
            
            date_obj = item.get("issued") or item.get("published-print") or {}
            date_parts = date_obj.get("date-parts", [[]])[0]
            pub_date = date_string(date_parts) if date_parts else "未知日期"
            
            isbn_list = item.get("ISBN", [])
            isbn_clean = re.sub(r'[^0-9X]', '', str(isbn_list[0])) if isbn_list else ""
            link = item.get("URL", f"https://doi.org/{item.get('DOI', '')}")
            
            image_url = get_best_cover(isbn_clean, title, author, publisher_name)
            
            records.append({
                "type": "Book", "title": title, "author": author, "publisher_journal": publisher_name, "issue_volume": "",
                "identifier": isbn_clean or link, "publish_date": pub_date, "abstract": "（API 擷取資訊）", "link": link, "image": image_url
            })
        return records
    except Exception as e:
        print(f"❌ [{publisher_name}] 擷取失敗: {e}")
        return []

def parse_urbanomic_forthcoming(html, base_url="https://www.urbanomic.com/book/"):
    soup = BeautifulSoup(html, 'html.parser')
    cards = soup.select('li.card, a.pubs-feature, article')
    recognized, books = 0, {}
    for card in cards:
        title_tag = card.select_one('.card-title, .pubs-feature-title, h2, h3')
        link_tag = card if card.name == 'a' else card.find('a', href=True)
        if not title_tag or not link_tag:
            continue
        link = urllib.parse.urljoin(base_url, link_tag.get('href', ''))
        parsed = urllib.parse.urlparse(link)
        if parsed.hostname not in {'urbanomic.com', 'www.urbanomic.com'} or not re.match(r'^/book/[^/]+/?$', parsed.path):
            continue
        title = title_tag.get_text(' ', strip=True)
        if not title:
            continue
        recognized += 1
        text = card.get_text(' ', strip=True)
        if not re.search(r'\bFORTHCOMING\b', text, re.I):
            continue
        date = card.select_one('.card-date, .pubs-feature-date')
        author = card.select_one('.card-by, .pubs-feature-by')
        img = card.find('img')
        image_url = (img.get('src') or img.get('data-src') or '') if img else ''
        books[link] = {
            'type': 'Book', 'title': title,
            'author': author.get_text(' ', strip=True) if author else 'Urbanomic',
            'publisher_journal': 'Urbanomic', 'identifier': link, 'link': link,
            'publish_date': date.get_text(' ', strip=True) if date else '即將出版',
            'abstract': '（即將出版之前瞻書目）',
            'image': urllib.parse.urljoin(base_url, image_url) if image_url else '',
            'is_manual': 0, 'category': '學術專著',
        }
    if not recognized:
        raise RuntimeError('Urbanomic: no recognizable book cards; page layout changed or access blocked')
    return list(books.values())


def crawl_urbanomic_forthcoming():
    print("🔍 [Urbanomic] 準備擷取 Forthcoming 書目...", flush=True)
    response = HTTP.get('https://www.urbanomic.com/book/', timeout=(10, 60))
    response.raise_for_status()
    return parse_urbanomic_forthcoming(response.text, response.url)


def crawl_utp():
    print("🔍 [東京大学出版会] 準備擷取新刊清單...")
    url = "https://www.utp.or.jp/search/new.html"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
    books = []
    
    try:
        res = requests.get(url, headers=headers, timeout=10)
        res.encoding = 'utf-8'
        soup = BeautifulSoup(res.text, 'html.parser')
        
        book_list = soup.find('div', class_='booklist')
        if not book_list:
            return books
            
        items = book_list.find_all('div', class_='item')
        
        for item in items:
            ttl_tag = item.find('div', class_='ttl').find('a')
            title = ttl_tag.get_text(strip=True) if ttl_tag else "未命名書籍"
            raw_link = ttl_tag['href'] if ttl_tag else ""
            link = f"https://www.utp.or.jp{raw_link}" if raw_link else url
            
            author_tag = item.find('div', class_='author')
            author = author_tag.get_text(separator=' ', strip=True) if author_tag else "東京大学出版会"
            
            img_tag = item.find('div', class_='image').find('img')
            image_url = img_tag['src'] if img_tag else ""
            
            pub_type = "Journal" if "UP " in title else "Book"
            
            books.append({
                "type": pub_type,
                "title": title,
                "author": author,
                "publisher_journal": "東京大学出版会",
                "identifier": link, 
                "link": link,
                "publish_date": datetime.utcnow().strftime("%Y-%m"), 
                "abstract": "（東京大学出版会新刊）",
                "image": image_url,
                "is_manual": 0,
                "category": "學術專著"
            })
    except Exception as e:
        print(f"❌ 東京大学出版会 爬取失敗: {e}")
        
    return books
    
def crawl_verso():
    print("🔍 [Verso Books] 準備擷取 Atom...")
    url = "https://www.versobooks.com/collections/catalog.atom"
    feed = feedparser.parse(url)
    books = []
    
    for entry in feed.entries:
        author = entry.author if 'author' in entry else "Verso Books"
        abstract_text = BeautifulSoup(entry.get("summary", ""), "html.parser").get_text()[:300]
        
        books.append({
            "type": "Book",
            "title": entry.title,
            "author": author,
            "publisher_journal": "Verso Books",
            "identifier": entry.link, 
            "link": entry.link,
            "publish_date": entry.get("published", datetime.utcnow().strftime("%Y-%m-%d")),
            "abstract": abstract_text,
            "image": "", 
            "is_manual": 0,
            "category": "學術專著"
        })
    return books
    
def crawl_seidosha():
    print("🔍 [青土社] 準備擷取單期目錄...")
    try:
        res = requests.get("https://www.seidosha.co.jp/", timeout=15)
        res.encoding = 'utf-8'
        soup = BeautifulSoup(res.text, "html.parser")
        items = soup.find("div", id="new_mag").find_all("div", class_="col-link-items")
        records = []
        
        for item in items:
            a_tag = item.find("a")
            raw_link = a_tag.get("href", "")
            link = f"https://www.seidosha.co.jp{raw_link.lstrip('.')}"
            
            issue_title = item.find("h3", class_="h5").get_text(strip=True)
            img_src = item.find("img").get("src", "")
            image_url = f"https://www.seidosha.co.jp{img_src}"
            
            journal_name = ""
            if "ユリイカ" in issue_title: journal_name = "ユリイカ"
            elif "現代思想" in issue_title: journal_name = "現代思想"
            
            is_journal = bool(journal_name)
            
            if is_journal:
                try:
                    inner_res = requests.get(link, timeout=15)
                    inner_res.encoding = 'utf-8'
                    inner_soup = BeautifulSoup(inner_res.text, "html.parser")
                    
                    info_area = inner_soup.find("div", class_="book-info-text")
                    if info_area:
                        lines = info_area.get_text(separator='\n').split('\n')
                        article_count = 0
                        for line in lines:
                            clean_line = line.strip()
                            
                            if '／' in clean_line:
                                parts = clean_line.split('／')
                                article_title = parts[0].strip()
                                article_author = parts[1].strip() if len(parts) > 1 else "未知作者"
                                
                                article_count += 1
                                records.append({
                                    "type": "Journal",
                                    "title": article_title,
                                    "author": article_author,
                                    "publisher_journal": journal_name, 
                                    "issue_volume": issue_title, 
                                    "identifier": f"{link}_art_{article_count}",
                                    "publish_date": datetime.utcnow().strftime("%Y-%m-%d"),
                                    "abstract": "（青土社單篇論文）",
                                    "link": link,
                                    "image": image_url
                                })
                        if article_count > 0:
                            continue 
                except Exception as e:
                    print(f"⚠️ 青土社目錄擷取失敗，退回整本記錄模式: {e}")

            id_match = re.search(r'id=(\d+)', link)
            identifier = f"seidosha_{id_match.group(1)}" if id_match else link
            records.append({
                "type": "Journal" if is_journal else "Book",
                "title": issue_title, 
                "author": item.find("p", class_="author").get_text(strip=True) or "青土社",
                "publisher_journal": journal_name if is_journal else "青土社", 
                "issue_volume": issue_title if is_journal else "", 
                "identifier": identifier, 
                "publish_date": datetime.utcnow().strftime("%Y-%m-%d"), 
                "abstract": "（青土社新刊）", 
                "link": link, 
                "image": image_url
            })
        return records
    except Exception as e: 
        print(f"❌ [青土社] 錯誤: {e}")
        return []        

# Journal watchlist: 30 requested journals plus 3 existing subscriptions.
# Electronic ISSNs are intentional: some print endpoints only contain archives.
# Each journal has its own durable completion status in crawler_health.
BACKFILL_JOURNALS = {
    "Grey Room": "1536-0105",
    "Political Geography": "0962-6298",
    "Public Culture": "1527-8018",
    "Representations": "1533-855X",
    "Social Text": "1527-1951",
    "Cultural Anthropology": "1548-1360",
}

JOURNALS = [
    ('1520-9857', 'MCLC (Modern Chinese Literature and Culture)'),
    ('2578-3491', 'PRISM: Theory and Modern Chinese Literature'),
    ('1673-7318', 'Frontiers of Literary Studies in China'),
    ('2768-3532', 'Chinese literature and thought today'),
    ('2687-8194', 'Literature and Modern China'),
    ('1750-8061', 'Journal of Chinese Cinemas'),
    ('2329-0048', 'Journal of Chinese Literature and Culture'),
    ('1067-9847', 'positions: asia critique'),
    ('1464-9373', 'Inter-Asia Cultural Studies'),
    ('2070-3449', 'China Perspectives'),
    ('1076-0962', 'ISLE: Interdisciplinary Studies in Literature and Environment'),
    ('1080-6520', 'Configurations'),
    ('0091-7729', 'Science Fiction Studies'),
    ('1468-8417', 'Green Letters: Studies in Ecocriticism'),
    ('0014-5483', 'Extrapolation'),
    ('1080-661X', 'New Literary History'),
    ('0093-1896', 'Critical Inquiry'),
    ('1460-2458', 'Cultural Critique'),
    ('0950-2386', 'Cultural Studies'),
    ('0010-4124', 'Comparative Literature'),
    ('2201-1919', 'Environmental Humanities'),
    ('2640-9747', 'Media+Environment'),
    ('1474-4740', 'cultural geographies'),
    ('0263-7758', 'Environment and Planning D: Society and Space'),
    ('2514-8486', 'Environment and Planning E: Nature and Space'),
    ('0309-1325', 'Progress in Human Geography'),
    ('0263-2764', 'Theory, Culture & Society'),
    ('0306-3127', 'Social Studies of Science'),
    ('0162-2439', 'Science, Technology, & Human Values'),
    ('0016-7185', 'Geoforum'),
    ('0190-3659', 'boundary 2'),
    ('2405-6472', 'Journal of World Literature (JWL)'),
    ('0010-4132', 'Comparative Literature Studies (CLS)'),
    *((issn, name) for name, issn in BACKFILL_JOURNALS.items()),
]

import argparse
import json
import sys
import time
from pathlib import Path
from datetime import timezone
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

HTTP = requests.Session()
HTTP.headers['User-Agent'] = 'MonoreaderScholar/2.0 (journal metadata tracking)'
HTTP.mount('https://', HTTPAdapter(max_retries=Retry(
    total=4, backoff_factor=2, status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=['GET'], respect_retry_after_header=True)))


def get_json(url, params=None):
    params = dict(params or {})
    email = os.getenv('CROSSREF_MAILTO', '').strip()
    if email:
        params['mailto'] = email
    time.sleep(1)
    response = HTTP.get(url, params=params, timeout=(10, 60))
    response.raise_for_status()
    return response.json()['message']


def plain(value):
    return BeautifulSoup(str(value or ''), 'html.parser').get_text(' ', strip=True)


def date_parts(item):
    issue_date = (item.get('journal-issue') or {}).get('published-print', {})
    for value in [issue_date] + [item.get(k, {}) for k in
                                 ('published-print', 'issued', 'published', 'published-online')]:
        parts = (value or {}).get('date-parts', [[]])[0]
        if parts and parts[0]:
            return tuple(int(v) for v in parts[:3])
    return ()


def date_string(parts):
    return '-'.join(str(v) if i == 0 else f'{v:02d}' for i, v in enumerate(parts))


def issue_key(item):
    volume = str(item.get('volume') or '').strip()
    issue = str(item.get('issue') or (item.get('journal-issue') or {}).get('issue') or '').strip()
    if issue:
        year = str(date_parts(item)[0]) if date_parts(item) else '未知年份'
        return (volume or year, issue, 'issue' if volume else 'year_issue')
    if volume:
        return (volume, '', 'volume')
    return None


def natural(value):
    return tuple((1, int(v)) if v.isdigit() else (0, v.casefold())
                 for v in re.findall(r'\d+|\D+', value))


def issue_label(key):
    volume, issue, kind = key
    if kind == 'year_issue':
        return f'{volume}, Issue {issue}'
    if issue:
        return f'Vol. {volume}, Issue {issue}'
    return f'Vol. {volume}（未提供期號）'


def collect_crossref(issn, since, max_pages=30):
    """Exhaust the date window; never silently accept truncated pagination."""
    cursor, records = '*', {}
    for _ in range(max_pages):
        message = get_json(f'https://api.crossref.org/journals/{issn}/works', {
            'filter': f'type:journal-article,from-pub-date:{since}',
            'rows': 500, 'cursor': cursor,
        })
        items = message.get('items', [])
        for item in items:
            if item.get('DOI'):
                records[item['DOI'].lower()] = item
        if len(items) < 500:
            return list(records.values())
        cursor = message.get('next-cursor')
        if not cursor:
            raise RuntimeError('Crossref pagination missing next-cursor; scan incomplete')
    raise RuntimeError(f'Crossref exceeded {max_pages} pages; narrow --since or raise --max-pages')


def journal_record(item, journal_name):
    doi = str(item.get('DOI') or '').strip().lower()
    title = plain((item.get('title') or [''])[0])
    if not doi or not title:
        raise ValueError('Crossref article has no DOI or title')
    key = issue_key(item)
    authors = [a.get('name') or ' '.join(filter(None, [a.get('given'), a.get('family')]))
               for a in item.get('author', [])]
    return {
        'type': 'Journal', 'title': title, 'author': ', '.join(filter(None, authors)),
        'publisher_journal': journal_name,
        'issue_volume': issue_label(key) if key else '未編期／Online First',
        'identifier': doi, 'publish_date': date_string(date_parts(item)),
        'abstract': plain(item.get('abstract')), 'link': 'https://doi.org/' + doi,
        'image': '',
    }


def select_journal_records(items, name, issues=3, include_online=True):
    groups = {issue_key(i) for i in items if issue_key(i)}
    ordered = sorted(groups, key=lambda k: (natural(k[0]), natural(k[1])), reverse=True)
    chosen = set(ordered[:issues])
    selected = [i for i in items if issue_key(i) in chosen or
                (include_online and issue_key(i) is None)]
    records = [journal_record(i, name) for i in selected]
    records.sort(key=lambda r: (r['publish_date'], r['identifier']), reverse=True)
    return records, [issue_label(k) for k in ordered[:issues]]


def fetch_journal_from_crossref(issn, journal_name, since=None, issues=3,
                                max_pages=30, include_online=True):
    since = since or f'{datetime.now(timezone.utc).year - 3}-01-01'
    items = collect_crossref(issn, since, max_pages)
    if not items:
        raise RuntimeError(f'Crossref has no articles since {since}; inspect publisher coverage')
    records, labels = select_journal_records(items, journal_name, issues, include_online)
    if not records:
        raise RuntimeError('No numbered issues or online-first articles found')
    print(f'  {journal_name}: {len(records)} articles; ' + ' / '.join(labels))
    return records


def initial_journal_import(client, name):
    if client is None:  # A preview cannot advance the checkpoint.
        return True
    rows = client.execute("SELECT status,error_msg FROM crawler_health WHERE source_name=?", [name]).rows
    if not rows:
        return True
    status, message = rows[0]
    return status != "OK" and not str(message or "").startswith("[2025-26 done] ")


def tracked_journal(name, initial, today, args):
    # Fetch all pages once. Use the issue publication date, not the DOI deposit date.
    # Don't let future volumes displace the latest published ones.
    since = "2025-01-01" if initial else max(args.since, "2025-01-01", shift_month(today, -12).isoformat())
    items = collect_crossref(BACKFILL_JOURNALS[name], since, args.max_pages)
    history, current = {}, []
    years = set()
    for item in items:
        parts = date_parts(item)
        if not parts:
            continue
        if initial and parts[0] in (2025, 2026) and issue_key(item):
            rec = journal_record(item, name)
            history[rec['identifier']] = rec
            years.add(parts[0])
        if parts[0] >= 2025 and parts <= (today.year, today.month, today.day):
            current.append(item)
    if initial and years != {2025, 2026}:
        raise RuntimeError("Missing 2025 or 2026 issue data; will retry this journal")
    recent, labels = select_journal_records(current, name, args.issues, not args.no_online_first)
    if not recent and not history:
        raise RuntimeError("Crossref returned no usable journal records")
    history.update((r['identifier'], r) for r in recent)
    print(f"  {name}: " + ("2025–2026 backfill + " if initial else "") +
          "latest issues " + " / ".join(labels))
    return sorted(history.values(), key=lambda r: (r['publish_date'], r['identifier']), reverse=True)


def parse_flsc_toc(html, base_url):
    soup = BeautifulSoup(html, 'html.parser')
    articles = []
    for card in soup.select('.article-list .article-l'):
        anchor, doi, citation = (card.select_one(c) for c in
                                 ('.j-title a[href]', '.j-doi', '.j-volumn'))
        if not anchor or not doi or not citation:
            raise RuntimeError('FLSC TOC metadata missing; page layout may have changed')
        match = re.search(r'(\d{4}),\s*(\d+)\(([^)]+)\)', citation.get_text(' ', strip=True))
        if not match:
            raise RuntimeError('FLSC volume/issue format unrecognised')
        author = card.select_one('.j-author')
        articles.append({
            'type': 'Journal', 'title': plain(anchor.get_text()),
            'author': plain(author.get_text()) if author else '',
            'publisher_journal': 'Frontiers of Literary Studies in China',
            'issue_volume': f'Vol. {match[2]}, Issue {match[3]}',
            'identifier': doi['href'].split('doi.org/')[-1].lower(),
            'publish_date': match[1], 'abstract': '',
            'link': urllib.parse.urljoin(base_url, anchor['href']), 'image': '',
        })
    if not articles:
        raise RuntimeError('FLSC current TOC empty or blocked')
    previous = next((a.get('href') for a in soup.find_all('a', href=True)
                     if a.get_text(strip=True) == 'Previous'), None)
    return articles, urllib.parse.urljoin(base_url, previous) if previous else None


def fetch_flsc_current(issues=3):
    url, records = 'https://journal.hep.com.cn/flsc/EN/current', {}
    for _ in range(issues):
        response = HTTP.get(url, timeout=(10, 60))
        response.raise_for_status()
        articles, previous = parse_flsc_toc(response.text, response.url)
        for item in articles:
            time.sleep(0.5)
            detail = HTTP.get(item['link'], timeout=(10, 60))
            detail.raise_for_status()
            soup = BeautifulSoup(detail.text, 'html.parser')
            def value(name):
                meta = soup.find('meta', attrs={'name':name})
                return meta.get('content','') if meta else ''
            if value('citation_doi').lower() != item['identifier']:
                raise RuntimeError('FLSC article DOI does not match TOC')
            # TOC had repeated unrelated abstracts: use individual article metadata.
            item['abstract'] = plain(value('citation_abstract'))
            item['publish_date'] = value('citation_publication_date').replace('/','-') or item['publish_date']
            records[item['identifier']] = item
        if not previous:
            break
        if urllib.parse.urlparse(previous).netloc != 'journal.hep.com.cn':
            raise RuntimeError('FLSC previous-issue link points outside publisher')
        url = previous
    return list(records.values())


def safe_error(text):
    for secret in (TURSO_DATABASE_URL, TURSO_TOKEN, GOOGLE_BOOKS_API_KEY):
        if secret:
            text = text.replace(secret, '[REDACTED]')
    return text


class RetryingDatabase:
    """Retry only transport failures; callers must use idempotent SQL.

    Three retries after the initial attempt. Never retry SQL/schema/auth errors.
    A new client is created after each failed transport, including lost replies.
    """
    def __init__(self):
        self.client = None
        self.retries = 0

    def close(self):
        client, self.client = self.client, None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass  # Cleanup must not hide the original failure or lose report.

    def _call(self, method, *args):
        for attempt in range(4):
            try:
                if self.client is None:
                    self.client = libsql_client.create_client_sync(
                        url=TURSO_DATABASE_URL, auth_token=TURSO_TOKEN)
                return getattr(self.client, method)(*args)
            except (aiohttp.ClientConnectionError, TimeoutError, ConnectionError):
                self.close()
                if attempt == 3:
                    raise
                self.retries += 1
                delay = 2 ** (attempt + 1)
                print(f'Database transport failure: reconnecting, retry {attempt + 1}/3 in {delay}s', flush=True)
                time.sleep(delay)

    def execute(self, *args):
        return self._call('execute', *args)

    def batch(self, statements):
        return self._call('batch', statements)


def check_schema(client):
    columns = {row[1] for row in client.execute('PRAGMA table_info(academic_pubs)').rows}
    required = {'type','title','author','publisher_journal','issue_volume','identifier',
                'publish_date','abstract','link','image','category','book_status'}
    if required - columns:
        raise RuntimeError('academic_pubs missing columns: ' + ', '.join(sorted(required - columns)))
    health_cols = {row[1] for row in client.execute('PRAGMA table_info(crawler_health)').rows}
    return columns, {'source_name','status','last_check','error_msg'} <= health_cols


def save_to_db(items, client=None, columns=None, discovery=False):
    owned = client is None
    if owned:
        client = RetryingDatabase()
    try:
        columns = columns or check_schema(client)[0]
        manual_guard = ' WHERE COALESCE(academic_pubs.is_manual, 0) = 0' if 'is_manual' in columns else ''
        if items and items[0].get('publisher_journal') in BACKFILL_JOURNALS and items[0].get('type') == 'Journal':
            manual_guard = (manual_guard or ' WHERE 1=1') + """
              AND academic_pubs.type='Journal'
              AND academic_pubs.publisher_journal=excluded.publisher_journal"""
        if discovery:
            # Protect personal records and other publishers, even on ISBN collision.
            manual_guard = (manual_guard or ' WHERE 1=1') + """
              AND academic_pubs.type='Book' AND COALESCE(academic_pubs.book_status,0)=0
              AND academic_pubs.publisher_journal=excluded.publisher_journal"""
        image_expr = ("COALESCE(NULLIF(academic_pubs.image,''),excluded.image)" if discovery
                      else "COALESCE(NULLIF(excluded.image,''),academic_pubs.image)")
        sql = f'''INSERT INTO academic_pubs
            (type,title,author,publisher_journal,issue_volume,identifier,publish_date,abstract,link,image,category,book_status)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,0)
            ON CONFLICT(identifier) DO UPDATE SET
              title=excluded.title,
              author=COALESCE(NULLIF(excluded.author,''),academic_pubs.author),
              issue_volume=CASE WHEN excluded.issue_volume IN ('','未編期／Online First')
                 AND COALESCE(academic_pubs.issue_volume,'') NOT IN ('','未編期／Online First')
                 THEN academic_pubs.issue_volume ELSE excluded.issue_volume END,
              publish_date=COALESCE(NULLIF(excluded.publish_date,''),academic_pubs.publish_date),
              abstract=COALESCE(NULLIF(excluded.abstract,''),academic_pubs.abstract),
              link=COALESCE(NULLIF(excluded.link,''),academic_pubs.link),
              image={image_expr}
        ''' + manual_guard
        statements = []
        for item in items:
            if not item.get('identifier') or not item.get('title'):
                raise ValueError('Refusing record without identifier or title')
            values = [item.get(k, '') or '' for k in ('type','title','author','publisher_journal',
                      'issue_volume','identifier','publish_date','abstract','link','image')]
            statements.append((sql, values + [item.get('category') or '未分類']))
        if statements:
            size = 40 if discovery or items[0].get("publisher_journal") in BACKFILL_JOURNALS else len(statements)
            for start in range(0,len(statements),size):
                client.batch(statements[start:start+size])
    finally:
        if owned:
            client.close()


def update_health(client, name, status, message):
    now = datetime.now(timezone.utc).isoformat()
    client.execute('''INSERT INTO crawler_health(source_name,status,last_check,error_msg)
        VALUES (?,?,?,?) ON CONFLICT(source_name) DO UPDATE SET
        status=excluded.status,
        last_check=CASE WHEN excluded.status='OK' THEN excluded.last_check
            ELSE COALESCE(NULLIF(crawler_health.last_check,''),excluded.last_check) END,
        error_msg=excluded.error_msg''', [name, status, now, message[:1500]])


def _polity_get(url, **kwargs):
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=(10, 40), **kwargs)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            return r
        except (requests.Timeout, requests.ConnectionError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)

POLITY_MONTHS = {name: i for i, name in enumerate('January February March April May June July August September October November December'.split(), 1)}
POLITY_API = 'https://polity-books-backend.prod.politybooks.wiley.host/wp-json'

def _polity_text(value):
    return BeautifulSoup(str(value or ''), 'html.parser').get_text(' ', strip=True)


def polity_candidates(data):
    """Only New Books, not homepage highlights, news, or new paperback editions."""
    if not isinstance(data, dict) or not isinstance(data.get('new_books'), list):
        raise ValueError('Polity: New Books schema changed')
    result = []
    for book in data['new_books']:
        if not isinstance(book, dict):
            raise ValueError('Polity: invalid book card')
        isbn = str(book.get('isbn', ''))
        slug = book.get('book_slug', '')
        if (not re.fullmatch(r'97[89]\d{10}', isbn)
                or sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(isbn)) % 10
                or not isinstance(slug, str) or not re.fullmatch(r'[a-z0-9-]+', slug)
                or not slug.endswith('--' + isbn) or not _polity_text(book.get('title'))):
            raise ValueError('Polity: book title, slug or ISBN failed validation')
        result.append(book)
    return result


def polity_record(card, payload):
    book = payload.get('book_detail') if isinstance(payload, dict) else None
    if not isinstance(book, dict) or book.get('book_slug') != card['book_slug']:
        raise ValueError('Polity: detail does not match requested book')
    formats = payload.get('available_formats', {})
    if not isinstance(formats, dict) or card['isbn'] not in {
            str(fmt.get('isbn', '')) for fmt in formats.values() if isinstance(fmt, dict)}:
        raise ValueError('Polity: detail ISBN does not match requested book')
    title = _polity_text(book.get('title'))
    if not title:
        raise ValueError('Polity: detail title missing')
    subtitle = _polity_text(book.get('subtitle'))
    if subtitle and subtitle.casefold() not in title.casefold():
        title += ': ' + subtitle
    authors = book.get('author_details') or card.get('author_details') or []
    raw_date = _polity_text(book.get('publishdate_default'))
    match = re.fullmatch(r'([A-Za-z]+)\s+(\d{4})', raw_date)
    if match and match[1] in POLITY_MONTHS:
        published = f'{int(match[2]):04d}-{POLITY_MONTHS[match[1]]:02d}'
    else:
        published = raw_date  # Retain original when no exact month can be identified.
    image = book.get('img_path') or card.get('img_path') or ''
    if image and not image.startswith(('https://', 'http://')):
        raise ValueError('Polity: unexpected image URL')
    return {'type': 'Book', 'title': title,
            'author': ', '.join(_polity_text(a.get('author')) for a in authors if isinstance(a, dict)),
            'publisher_journal': 'Polity', 'identifier': card['isbn'],
            'issue_volume': '', 'publish_date': published,
            'abstract': _polity_text(book.get('description')), 'image': image,
            'link': 'https://www.politybooks.com/bookdetail?book_slug=' + card['book_slug'],
            'category': '學術專著', 'is_manual': 0}


def crawl_polity(countries=('GB', 'US')):
    candidates = {}
    for country in countries:
        if country not in ('GB', 'US'):
            raise ValueError('Polity: supported regions are GB and US')
        data = _polity_get(f'{POLITY_API}/home/v1/home-content/{country}').json()
        for card in polity_candidates(data):
            candidates.setdefault(card['isbn'], (country, card))
    records = []
    # Bounded sequential requests: no browser or new dependency required.
    for country, card in candidates.values():
        data = _polity_get(f"{POLITY_API}/book/v1/bookdetail/{country}/{card['book_slug']}").json()
        records.append(polity_record(card, data))
        time.sleep(.2)
    return records


# Biblioapp 1.05. Window boundaries use the source's actual date precision.
HK = timezone(timedelta(hours=8))
KYOTO = '京都大学学術出版会'
NAGOYA = '名古屋大学出版会'
IBUN = '以文社'
CALIFORNIA = 'University of California Press'
CHICAGO = 'University of Chicago Press'
ZONE = 'Zone Books'
BOOK_PREFIXES = {
    'University of Minnesota Press': '10.5749',
    'Columbia University Press': '10.7312',
    'Harvard University Press': '10.4159',
    'NYU Press': '10.18574',
    CHICAGO: '10.7208',
}
NEW_PRESSES = [KYOTO, NAGOYA, IBUN, CALIFORNIA, ZONE, *BOOK_PREFIXES]
BOOK_TYPES = 'type:book,type:monograph,type:edited-book'


def shift_month(day, delta):
    y, m = divmod(day.year * 12 + day.month - 1 + delta, 12)
    return date(y, m + 1, min(day.day, calendar.monthrange(y, m + 1)[1]))


def publication_window(client, name, today):
    # last_check is advanced only AFTER all writes for this publisher succeed.
    last = None
    if client:
        rows = client.execute('SELECT last_check,error_msg FROM crawler_health WHERE source_name=?', [name]).rows
        if rows and rows[0][0] and not str(rows[0][1]).startswith('[initial] '):
            dt = datetime.fromisoformat(str(rows[0][0]).replace('Z', '+00:00'))
            last = (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(HK).date()
    return (last or shift_month(today, -12), shift_month(today, 3), last is None)


def in_window(stamp, start, end):
    if not re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?', stamp):
        return False
    if len(stamp) == 4:
        # A future year alone is insufficient evidence of publication within 3 months.
        return int(stamp) == shift_month(end, -3).year
    date.fromisoformat(stamp + ('-01' if len(stamp) == 7 else ''))
    return start.isoformat()[:len(stamp)] <= stamp <= end.isoformat()[:len(stamp)]


def book_isbn(raw):
    digits = re.sub(r'[^0-9]', '', str(raw or ''))
    if len(digits) == 13 and digits.startswith(('978','979')) and not sum(
            int(n) * (3 if i % 2 else 1) for i, n in enumerate(digits)) % 10:
        return digits
    return ''


def book(name, stamp, title, author, isbn, url, image='', summary=''):
    if not title or not stamp or not url.startswith('https://'):
        raise ValueError(f'{name}: incomplete book metadata at {url}')
    ident = book_isbn(isbn)
    if not image and ident:
        image = f'https://covers.openlibrary.org/b/isbn/{ident}-M.jpg?default=false'
    return dict(type='Book', title=title.strip(), author=author.strip(),
                publisher_journal=name, issue_volume='', identifier=ident or url,
                publish_date=stamp, abstract=summary[:5000], link=url,
                image=image if image.startswith('https://') else '', category='未分類')


def cr_books(name, start, end):
    aliases = {name, 'The ' + name}
    if name == 'NYU Press':
        aliases.add('New York University Press')
    url = f'https://api.crossref.org/prefixes/{BOOK_PREFIXES[name]}/works'
    # Include partially dated books at a month boundary. Recheck dates locally.
    filters = f'{BOOK_TYPES},from-pub-date:{start.replace(day=1)},until-pub-date:{end}'
    offset, seen = 0, set()
    while True:
        page = get_json(url, {'filter': filters, 'sort':'published', 'order':'desc',
                              'rows':100, 'offset':offset})
        items = page['items']
        before = len(seen)
        for item in items:
            doi = item['DOI'].lower()
            if doi in seen:
                continue
            seen.add(doi)
            if (item.get('publisher') or '').strip() not in aliases:
                continue
            stamp = date_string((item.get('published') or {}).get('date-parts', [[]])[0] or date_parts(item))
            if not in_window(stamp, start, end):
                continue
            title = ': '.join(plain(v[0]) for v in [item.get('title'),item.get('subtitle')] if v)
            people = item.get('author') or item.get('editor') or []
            author = ', '.join(p.get('name') or ' '.join(filter(None,[p.get('given'),p.get('family')])) for p in people)
            isbns = [i.get('value') for i in item.get('isbn-type',[]) if i.get('type') == 'print']
            isbns.extend(item.get('ISBN') or [])
            identifiers = list(dict.fromkeys(filter(None,map(book_isbn,isbns))))
            record = book(name, stamp, title, author, next(iter(identifiers),''), 'https://doi.org/'+doi,
                          summary=plain(item.get('abstract')))
            record['_isbns'] = identifiers
            yield record
        offset += len(items)
        if offset >= int(page['total-results']):
            break
        if not items or len(seen) == before:
            raise ValueError(f'{name}: incomplete Crossref pagination')


def source_page(url):
    time.sleep(2.1 if urlsplit(url).hostname == 'press.uchicago.edu' else .35)
    r = HTTP.get(url, timeout=(10,35))
    r.raise_for_status()
    if urlsplit(r.url).hostname != urlsplit(url).hostname:
        raise ValueError(f'Unexpected redirect from {url}')
    return BeautifulSoup(r.content, 'html.parser')


def meta(soup, key):
    node = soup.find('meta', attrs={'property' if ':' in key else 'name': key})
    return node.get('content','').strip() if node else ''


def words(node):
    return ' '.join(node.stripped_strings) if node else ''


def month_label(raw):
    for fmt in ['%B %Y','%b %Y']:
        try:
            return datetime.strptime(raw, fmt).strftime('%Y-%m')
        except ValueError:
            pass
    raise ValueError('Unexpected publication month: ' + raw[:60])


def jp_date(raw):
    m = re.search(r'(20\d\d)[年/](\d{1,2})(?:月(?:(\d{1,2})日)?)?', unicodedata.normalize('NFKC',raw))
    return date_string(tuple(int(n) for n in m.groups() if n)) if m else ''


def kyoto_books(start, end):
    root = 'https://www.kyoto-up.or.jp'
    seen = set()
    for skip in range(0,400,20):
        # Detail search includes forthcoming titles, unlike the short new releases page.
        page = source_page(f'{root}/search.php?st=2&start={skip}')
        links = list(dict.fromkeys(a['href'] for a in page.select('a[href^="/books/"]')))
        dates = []
        for href in links:
            if href in seen or not re.fullmatch(r'/books/[\w.-]+',href):
                continue
            seen.add(href)
            url = root+href
            b = source_page(url)
            stamp = jp_date(' '.join(words(x) for x in b.select('.book_desc_info') if '発行年月' in words(x)))
            if not stamp:
                raise ValueError('Kyoto: missing publication month at '+url)
            dates.append(stamp)
            if in_window(stamp,start,end):
                title = ' '.join(words(n) for n in b.select('.book_desc_title,.book_desc_subtitle'))
                yield book(KYOTO,stamp,title,words(b.select_one('.book_desc_author')),
                           href.split('/')[-1],url,meta(b,'og:image'),meta(b,'og:description'))
        if not dates:
            raise ValueError('Kyoto: empty or repeated results')
        if max(dates) < start.isoformat()[:7] or not any('次' in a.text for a in page.select('.page_link')):
            return
    raise ValueError('Kyoto: pagination limit reached')


def feed_links(url):
    try:
        r = HTTP.get(url,timeout=(8,20))
        r.raise_for_status()
        return [e.link for e in feedparser.parse(r.content).entries if e.get('link')]
    except requests.RequestException:
        return []  # The official paginated archive remains available.


def nagoya_books(start, end):
    root = 'https://www.unp.or.jp'
    feed = feed_links(root+'/category/new/feed')
    home = source_page(root+'/')
    for heading in home.select('#sidebar02 h3'):
        if '近刊' not in words(heading.find_previous('h2')):
            continue
        stamp = jp_date(words(heading))
        if not in_window(stamp,start,end):
            continue
        nodes = list(heading.find_next_siblings('p',limit=3))
        if len(nodes)<3 or not nodes[2].select_one('a[href*="/ISBN/"]'):
            continue
        url = urljoin(root,nodes[2].a['href'])
        yield book(NAGOYA,stamp,words(nodes[0]),next(nodes[1].stripped_strings,''),
                   url.split('/')[-1],url)
    # Feed dates are post dates. Resolve the release month from the archive.
    stamp = ''
    for n in range(1,16):
        url = root+'/category/new'+(f'/page/{n}' if n>1 else '')
        page = source_page(url)
        rows = page.select('.category-new .alpha h3 a[href*="ISBN"]')
        if not rows:
            raise ValueError('Nagoya: unrecognized archive')
        for a in sorted(rows, key=lambda a: feed.index(a['href']) if a['href'] in feed else len(feed)):
            block = a.find_parent(class_='category-new')
            header = a.find_previous('p',class_='post_date')
            stamp = jp_date(words(header)) or stamp
            if not stamp:
                raise ValueError('Nagoya: missing publication month')
            if not in_window(stamp,start,end):
                continue
            ps = block.select('.alpha > .entry > p')
            img = block.select_one('img[src]')
            detail_url = urljoin(root,a['href'])
            yield book(NAGOYA,stamp,words(a),next(ps[-1].stripped_strings,'') if ps else '',
                       a['href'].split('/')[-1],detail_url,
                       urljoin(root,img['src']) if img else '',words(ps[0]) if len(ps)>1 else '')
        if stamp < start.isoformat()[:7] or not page.select_one(f'a[href$="/page/{n+1}"]'):
            break
    else:
        raise ValueError('Nagoya: pagination limit reached')



def ibun_books(start, end):
    base = 'https://www.ibunsha.co.jp/category/new-titles/'
    pending = feed_links(base+'feed/')
    seen = set()
    for i in range(1,16):
        page = source_page(base if i==1 else base+f'page/{i}/')
        rows = page.select('article.category-new-titles')
        if not rows:
            raise ValueError('Ibunsha: unrecognized archive')
        pending.extend(a['href'] for row in rows for a in row.select('a[href*="/books/"]'))
        dates = []
        for url in dict.fromkeys(pending):
            if url in seen or not url.startswith('https://www.ibunsha.co.jp/books/'):
                continue
            seen.add(url)
            b = source_page(url)
            raw = unicodedata.normalize('NFKC',words(b.select_one('article .entry-content')))
            match = re.search(r'(20\d\d年\s*\d+月(?:\s*\d+日)?)\s*(?:発売|刊行|発行|予定|発刊)',raw)
            stamp = jp_date(re.sub(r'\s+','',match[1])) if match else jp_date(raw[:200])
            if not stamp:
                raise ValueError('Ibunsha: missing release date at '+url)
            dates.append(stamp)
            if not in_window(stamp,start,end):
                continue
            head = meta(b,'og:title') or words(b.title).split(' – ')[0]
            title,_,author = re.sub(r'^【[^】]*】','',head).partition('／')
            isbn = re.search(r'ISBN(?:-13)?[\s:]*((?:97[89])(?:[-\s]*\d){10})',raw)
            yield book(IBUN,stamp,title,author,isbn[1] if isbn else url.split('/')[-2],
                       url,meta(b,'og:image'),meta(b,'og:description'))
        pending = []
        if not dates:
            raise ValueError('Ibunsha: no dated books')
        if min(dates)<start.isoformat() or not page.select_one('a.next.page-numbers'):
            return
    raise ValueError('Ibunsha: pagination limit reached')


def california_books(start,end):
    root = 'https://www.ucpress.edu'
    seen = set()
    for n in range(1,81):
        page = source_page(root+'/books/browse'+(f'?page={n}' if n>1 else ''))
        dates = []
        for card in page.select('div[class*="BookCard_bookCard__"]'):
            a = card.select_one('a[href^="/books/"]')
            if not a or a['href'] in seen:
                continue
            seen.add(a['href'])
            stamp = month_label(words(card.select_one('.text-neutral-70')))
            dates.append(stamp)
            if not in_window(stamp,start,end):
                continue
            url = root+a['href']
            title = re.sub(r'\s+: ',': ',words(a))
            author = re.sub(r'^by\s+','',words(a.find_next_sibling('div')))
            author = re.sub(r'\s+\(\s*(Author|Editor)\s*\)','',author).replace(' ,',',')
            img = card.select_one('img[src]')
            src = img['src'] if img else ''
            image = parse_qs(urlsplit(src).query).get('url',[src])[0]
            isbn = re.search(r'(97[89]\d{10})',image)
            if not isbn:
                detail = source_page(url)
                image = meta(detail,'og:image')
                isbn = re.search(r'ISBN:\s*(97[89]\d{10})',words(detail))
            yield book(CALIFORNIA,stamp,title,author,isbn[1] if isbn else '',url,image)
        if not dates:
            raise ValueError('UC Press: no new page of dated titles')
        if max(dates)<start.isoformat()[:7]:
            return
    raise ValueError('UC Press: pagination limit reached')


def zone_books(start, end):
    root = 'https://www.zonebooks.org'
    seen = set()
    for n in range(1,12):
        page = source_page(root+'/books'+(f'?page={n}' if n>1 else ''))
        years = []
        for a in page.select('a[href^="/books/"]'):
            path = a['href']
            if path in seen or not re.match(r'^/books/\d+-',path):
                continue
            seen.add(path)
            b = source_page(root+path)
            raw = words(b)
            year = re.search(r'Published:\s*([^:]{0,24}?)(20\d{2})',raw)
            isbn = re.search(r'ISBN:\s*([\d-]+)',raw)
            if not year:
                raise ValueError('Zone: missing publication year at '+path)
            years.append(year[2])
            stamp = year[2]
            for month, number in POLITY_MONTHS.items():
                if month[:3].casefold() in year[1].casefold():
                    stamp += f'-{number:02d}'
                    break
            if in_window(stamp,start,end):
                yield book(ZONE,stamp,words(b.h1),words(b.select_one('.book-banner__authors')),
                           isbn[1] if isbn else '',root+path,meta(b,'og:image'),
                           words(b.select_one('.book-description')))
        if not years:
            raise ValueError('Zone: no dated books')
        if min(years)<start.isoformat()[:4] or not page.select_one(f'a[href="/books?page={n+1}"]'):
            return
    raise ValueError('Zone: pagination limit reached')


def chicago_books(start,end):
    # Chicago's sitemap has no dates. Use Crossref for historical coverage,
    # and the publisher's current HTML catalog for not-yet-registered books.
    root = 'https://press.uchicago.edu'
    records = list(cr_books(CHICAGO,start,end))
    index = source_page(root+'/books/catalogs.html')
    links = {a['href'] for a in index.select('a[href^="/ucp/books/sortedCatalog/"]')}
    if not links and not index.select_one('a[href*="seasonal-catalogs/"]'):
        raise ValueError('Chicago: seasonal catalog index changed')
    seen = set()
    for path in sorted(links):
        page = source_page(root+path)
        urls = {a['href'] for a in page.select('a[href^="/ucp/books/book/chicago/"]')}
        if not urls:
            raise ValueError('Chicago: seasonal catalog contains no Chicago books')
        for href in sorted(urls-seen):
            seen.add(href)
            b = source_page(root+href)
            stamp = month_label(meta(b,'pubdate'))
            if not in_window(stamp,start,end):
                continue
            ids = list(dict.fromkeys(re.findall(r'pubDateJson\[(97[89]\d{10})\]',str(b))))
            row = book(CHICAGO,stamp,meta(b,'booktitle'),meta(b,'authorname'),
                       next(iter(ids),''),root+href,meta(b,'og:image'),meta(b,'og:description'))
            row['_isbns'] = ids
            yield row
    yield from records


def changed_books(client, name, records):
    # Do not repeatedly write older year-only entries or replace a more precise date.
    if not records:
        return []
    fields = ('identifier','title','author','publish_date','link')
    existing = client.execute('SELECT '+','.join(fields)+
        " FROM academic_pubs WHERE type='Book' AND publisher_journal=?", [name]).rows
    known = {row[0]:tuple(row[1:]) for row in existing}
    changes = []
    for row in records:
        old = known.get(row['identifier'])
        if old and (old == tuple(row[k] for k in fields[1:]) or
                    (len(old[2] or '') > len(row['publish_date']) and
                     old[2].startswith(row['publish_date']))):
            continue
        changes.append(row)
    return changes


def new_books(name, start, end):
    fetch = {KYOTO:kyoto_books, NAGOYA:nagoya_books, IBUN:ibun_books,
             CALIFORNIA:california_books, ZONE:zone_books, CHICAGO:chicago_books}.get(name)
    rows = fetch(start,end) if fetch else cr_books(name,start,end)
    seen = set()
    for row in rows:
        ids = set(row.pop('_isbns', [])) | {row['identifier'],row['link']}
        if seen.isdisjoint(ids):
            yield row
        seen.update(ids)



def beyond_horizon(raw, today):
    """Apply the upper limit to existing sources without changing their original date format."""
    from email.utils import parsedate_to_datetime
    stamp = str(raw or '').strip()
    iso = re.match(r'^\d{4}(?:-\d{2}(?:-\d{2})?)?(?=$|T|\s)',stamp)
    if iso:
        stamp = iso[0]
    else:
        try:
            stamp = parsedate_to_datetime(stamp).date().isoformat()
        except (TypeError, ValueError, OverflowError):
            for fmt in ('%B %Y','%b %Y','%d %B %Y','%B %d, %Y'):
                try:
                    stamp = datetime.strptime(stamp,fmt).strftime('%Y-%m-%d' if '%d' in fmt else '%Y-%m')
                    break
                except ValueError:
                    pass
            else:
                return False
    return int(stamp) > today.year if len(stamp)==4 else stamp > shift_month(today,3).isoformat()[:len(stamp)]



def main(argv=None):
    parser = argparse.ArgumentParser(description='Monoreader books and journal issue tracker')
    parser.add_argument('--dry-run', action='store_true', help='Fetch without connecting to Turso')
    parser.add_argument('--journals-only', action='store_true')
    parser.add_argument('--publisher', action='append', default=[], choices=['MIT Press', 'Duke University Press', '東京大学出版会', 'Verso Books', 'Urbanomic', '青土社', 'Polity', *NEW_PRESSES], help='Only selected publishers; repeatable')
    parser.add_argument('--journal', action='append', default=[], help='ISSN or exact name; repeatable')
    parser.add_argument('--since', default=f'{datetime.now(timezone.utc).year - 3}-01-01')
    parser.add_argument('--issues', type=int, default=3)
    parser.add_argument('--max-pages', type=int, default=30)
    parser.add_argument('--no-online-first', action='store_true')
    parser.add_argument('--report', default='scholar-crawl-report.json')
    args = parser.parse_args(argv)
    if args.publisher and (args.journals_only or args.journal):
        parser.error('--publisher cannot be combined with journal filters')
    datetime.strptime(args.since, '%Y-%m-%d')
    if args.issues < 1 or args.max_pages < 1:
        parser.error('--issues and --max-pages must be positive')
    known = {s for pair in JOURNALS for s in pair}
    if set(args.journal) - known:
        parser.error('Unknown --journal: ' + ', '.join(set(args.journal) - known))
    client, columns, health = None, None, False
    if not args.dry_run:
        if not TURSO_DATABASE_URL or (not TURSO_DATABASE_URL.startswith('file:') and not TURSO_TOKEN):
            parser.error('Set TURSO_DATABASE_URL and TURSO_AUTH_TOKEN (or TURSO_TOKEN)')
        client = RetryingDatabase()
        try:
            columns, health = check_schema(client)
        except Exception:
            client.close()
            raise
    report = {'started_at': datetime.now(timezone.utc).isoformat(), 'dry_run': args.dry_run,
              'since': args.since, 'sources': []}
    sources = []
    if not args.journals_only and not args.journal:
        sources.extend([
            ('MIT Press', lambda: fetch_from_crossref('281', 'MIT Press')),
            ('Duke University Press', lambda: fetch_from_crossref('73', 'Duke University Press')),
            ('東京大学出版会', crawl_utp), ('Verso Books', crawl_verso),
            ('Urbanomic', crawl_urbanomic_forthcoming), ('青土社', crawl_seidosha),
            ('Polity', crawl_polity),
            *((n, None) for n in NEW_PRESSES),
        ])
    if args.publisher:
        sources = [(name, fetch) for name, fetch in sources if name in args.publisher]
    for issn, name in ([] if args.publisher else JOURNALS):
        if args.journal and issn not in args.journal and name not in args.journal:
            continue
        if name in BACKFILL_JOURNALS:
            sources.append((name, None))
        elif name == 'Frontiers of Literary Studies in China':
            sources.append((name, lambda: fetch_flsc_current(args.issues)))
        else:
            sources.append((name, lambda issn=issn, name=name: fetch_journal_from_crossref(
                issn, name, args.since, args.issues, args.max_pages, not args.no_online_first)))
    try:
        for name, fetch in sources:
            entry = {'source': name, 'status': 'OK', 'count': 0, 'fetched_count': 0,
                     'write_status': 'not_attempted', 'stage': 'fetch_parse'}
            retries_before = client.retries if client else 0
            try:
                today = datetime.now(HK).date()
                if name in BACKFILL_JOURNALS:
                    if client and not health:
                        raise RuntimeError("Missing crawler_health columns for journal import tracking")
                    entry["initial"] = initial_journal_import(client, name)
                    records = tracked_journal(name, entry["initial"], today, args)
                elif name in NEW_PRESSES:
                    if client and not health:
                        raise RuntimeError('Missing crawler_health columns for tracking the first successful import')
                    start, end, initial = publication_window(client,name,today)
                    entry.update(initial=initial, window_start=str(start), window_end=str(end))
                    records = list(new_books(name,start,end))
                    if not records and initial:
                        raise RuntimeError('Empty initial import; retry on next run')
                else:
                    records = fetch()
                    if not records and name != 'Urbanomic':
                        raise RuntimeError('Source returned no records; inspect source/API availability')
                    # Keep existing collection behavior, but defer dated books outside the horizon.
                    records = [r for r in records if r.get('type')!='Book' or
                               not beyond_horizon(r.get('publish_date',''),today)]
                entry['fetched_count'] = len(records)
                if client and name in NEW_PRESSES:
                    records = changed_books(client,name,records)
                if not records:
                    entry['message'] = 'No new or changed books in this publication window'
                if client and records:
                    entry.update(stage='database_write', write_status='pending')
                    save_to_db(records, client, columns, discovery=name in NEW_PRESSES)
                    entry['write_status'] = 'success'
                elif args.dry_run:
                    entry['write_status'] = 'dry_run'
                entry['stage'] = 'complete'
                entry.update(count=len(records), issues=sorted({r.get('issue_volume','') for r in records}),
                             newest_publication=max((r.get('publish_date','') for r in records), default=''))
            except Exception as exc:
                entry.update(status='ERROR', error=safe_error(f'{type(exc).__name__}: {exc}'))
                if entry['write_status'] == 'pending':
                    entry['write_status'] = 'unconfirmed'
                print(safe_error(traceback.format_exc()), file=sys.stderr)
                print(f'::error title=Scholar crawler::{name}: {type(exc).__name__}', file=sys.stderr)
            if client and health:
                try:
                    message = entry.get('error', '')
                    if name in BACKFILL_JOURNALS and entry["status"] != "OK":
                        if "initial" not in entry:
                            raise RuntimeError("Checkpoint read failed; leave previous health row intact")
                        if not entry["initial"]:
                            message = "[2025-26 done] " + message
                    if name in NEW_PRESSES and entry['status'] != 'OK':
                        # Preserve the pending initial import across failed retries.
                        if 'initial' not in entry:
                            raise RuntimeError('Checkpoint read failed; leave previous health row intact')
                        if entry['initial']:
                            message = '[initial] ' + message
                    update_health(client, name, entry['status'], message)
                except Exception as exc:
                    entry.update(status='ERROR', health_error=safe_error(f'{type(exc).__name__}: {exc}'))
                    print(safe_error(traceback.format_exc()), file=sys.stderr)
            entry['database_retries'] = (client.retries if client else 0) - retries_before
            report['sources'].append(entry)
            print(json.dumps(entry, ensure_ascii=False), flush=True)
    finally:
        if client:
            client.close()
        report['finished_at'] = datetime.now(timezone.utc).isoformat()
        Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return int(any(e['status'] != 'OK' for e in report['sources']))


if __name__ == '__main__':
    sys.exit(main())
