#!/usr/bin/env python3
"""HackForums.net CLI — a command-line interface for HackForums.net (MyBB forums)."""

import argparse
import getpass
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
from contextlib import contextmanager
from html.parser import HTMLParser
from datetime import datetime
import tempfile
import http.cookiejar

# ── Config ────────────────────────────────────────────────────────────────────

CONFIG_PATH = Path.home() / ".config" / "hfcli" / "config.json"
BASE_URL = "https://hackforums.net"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:120.0) Gecko/20100101 Firefox/120.0"
REQUEST_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_DELAY = 1

# ── Colours ───────────────────────────────────────────────────────────────────

def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m"

def ok(msg: str) -> None:
    print(_c("32", f"[+] {msg}"))

def err(msg: str) -> None:
    print(_c("31", f"[-] {msg}"), file=sys.stderr)

def info(msg: str) -> None:
    print(_c("36", f"[*] {msg}"))

def warn(msg: str) -> None:
    print(_c("33", f"[!] {msg}"))

def success(msg: str) -> None:
    print(_c("92", f"[✓] {msg}"))

def debug(msg: str) -> None:
    if os.environ.get("HF_DEBUG"):
        print(_c("90", f"[DEBUG] {msg}"))

_ANSI_RE = re.compile(r'\033\[[0-9;]*m')

def _vlen(s: str) -> int:
    return len(_ANSI_RE.sub('', str(s)))

def _pad(s: str, width: int) -> str:
    return str(s) + ' ' * max(0, width - _vlen(s))

def table(headers: List[str], rows: List[List[str]]) -> None:
    if not rows:
        return
    widths = [max(_vlen(r[i]) for r in ([headers] + rows)) for i in range(len(headers))]
    sep = "  "
    print(_c("1", sep.join(_pad(h, widths[i]) for i, h in enumerate(headers))))
    print(_c("90", sep.join("-" * w for w in widths)))
    for row in rows:
        print(sep.join(_pad(v, widths[i]) for i, v in enumerate(row)))

# ── HTML Parser for stripping tags ────────────────────────────────────────────

class MLStripper(HTMLParser):
    def __init__(self):
        super().__init__()
        self.reset()
        self.strict = False
        self.convert_charrefs = True
        self.text = []
    
    def handle_data(self, d):
        self.text.append(d)
    
    def get_data(self):
        return ''.join(self.text)

def strip_html(html: str) -> str:
    """Strip HTML tags from string."""
    if not html:
        return ""
    s = MLStripper()
    s.feed(html)
    return s.get_data()

def clean_text(text: str) -> str:
    """Clean text by removing extra whitespace and HTML."""
    text = strip_html(text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def parse_bbcode(text: str) -> str:
    """Simple BBCode to plain text conversion."""
    if not text:
        return ""
    
    # Common BBCode tags
    bbcode_replacements = [
        (r'\[b\](.*?)\[/b\]', r'\1'),
        (r'\[i\](.*?)\[/i\]', r'\1'),
        (r'\[u\](.*?)\[/u\]', r'\1'),
        (r'\[s\](.*?)\[/s\]', r'\1'),
        (r'\[color=.*?\](.*?)\[/color\]', r'\1'),
        (r'\[size=.*?\](.*?)\[/size\]', r'\1'),
        (r'\[font=.*?\](.*?)\[/font\]', r'\1'),
        (r'\[url=(.*?)\](.*?)\[/url\]', r'\2 (\1)'),
        (r'\[url\](.*?)\[/url\]', r'\1'),
        (r'\[quote\](.*?)\[/quote\]', r'> \1'),
        (r'\[quote=.*?\](.*?)\[/quote\]', r'> \1'),
        (r'\[code\](.*?)\[/code\]', r'```\n\1\n```'),
        (r'\[php\](.*?)\[/php\]', r'```php\n\1\n```'),
        (r'\[list\](.*?)\[/list\]', r'\1'),
        (r'\[\*\](.*?)', r'  • \1'),
        (r'\[img\](.*?)\[/img\]', r'[Image: \1]'),
        (r'\[video=.*?\](.*?)\[/video\]', r'[Video: \1]'),
        (r'\[youtube\](.*?)\[/youtube\]', r'[YouTube: \1]'),
    ]
    
    for pattern, replacement in bbcode_replacements:
        text = re.sub(pattern, replacement, text, flags=re.DOTALL | re.IGNORECASE)
    
    return clean_text(text)

# ── Config management ─────────────────────────────────────────────────────────

def load_config() -> Dict[str, Any]:
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text())
        except json.JSONDecodeError:
            warn("Config file corrupted, using defaults")
            return {}
    return {}

def save_config(cfg: Dict[str, Any]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', dir=CONFIG_PATH.parent, delete=False) as tmp:
        json.dump(cfg, tmp, indent=2)
        tmp_path = Path(tmp.name)
    tmp_path.chmod(0o600)
    tmp_path.rename(CONFIG_PATH)

def get_credentials() -> Tuple[Optional[str], Optional[str]]:
    """Get stored credentials or return None."""
    cfg = load_config()
    return cfg.get("username"), cfg.get("password")

def save_credentials(username: str, password: str) -> None:
    """Save credentials (encrypted in production, plain for demo)."""
    cfg = load_config()
    cfg["username"] = username
    cfg["password"] = password  # In production, use encryption
    save_config(cfg)

def clear_credentials() -> None:
    cfg = load_config()
    cfg.pop("username", None)
    cfg.pop("password", None)
    cfg.pop("cookies", None)
    save_config(cfg)

# ── HTTP client with cookie handling ─────────────────────────────────────────

class CookieJarWithSave(http.cookiejar.CookieJar):
    """Cookie jar that can save/load cookies."""
    def save_to_file(self, filepath: Path):
        cookies = []
        for cookie in self:
            cookies.append({
                'name': cookie.name,
                'value': cookie.value,
                'domain': cookie.domain,
                'path': cookie.path,
                'secure': cookie.secure,
                'expires': cookie.expires,
            })
        filepath.write_text(json.dumps(cookies))
    
    def load_from_file(self, filepath: Path):
        if filepath.exists():
            try:
                cookies = json.loads(filepath.read_text())
                for cookie_data in cookies:
                    self.set_cookie(http.cookiejar.Cookie(
                        version=0,
                        name=cookie_data['name'],
                        value=cookie_data['value'],
                        port=None,
                        port_specified=False,
                        domain=cookie_data['domain'],
                        domain_specified=True,
                        domain_initial_dot=False,
                        path=cookie_data['path'],
                        path_specified=True,
                        secure=cookie_data['secure'],
                        expires=cookie_data.get('expires'),
                        discard=False,
                        comment=None,
                        comment_url=None,
                        rest={}
                    ))
                return True
            except:
                return False
        return False

cookie_jar = CookieJarWithSave()
cookie_processor = urllib.request.HTTPCookieProcessor(cookie_jar)
opener = urllib.request.build_opener(cookie_processor)
urllib.request.install_opener(opener)

@contextmanager
def _make_request(req: urllib.request.Request):
    """Context manager for handling HTTP requests with retries."""
    for attempt in range(MAX_RETRIES):
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as response:
                yield response
                return
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < MAX_RETRIES - 1:
                wait_time = RETRY_DELAY * (2 ** attempt)
                warn(f"HTTP {e.code}, retrying in {wait_time}s...")
                time.sleep(wait_time)
                continue
            raise
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if attempt < MAX_RETRIES - 1:
                wait_time = RETRY_DELAY * (2 ** attempt)
                warn(f"Connection error: {e}, retrying in {wait_time}s...")
                time.sleep(wait_time)
                continue
            raise

def _request(url: str, data: Optional[Dict] = None, 
             headers: Optional[Dict] = None, method: str = "GET") -> Tuple[str, Dict]:
    """Make HTTP request and return (html, headers)."""
    full_url = url if url.startswith('http') else BASE_URL + url
    
    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Accept-Encoding": "gzip, deflate, br",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }
    if headers:
        req_headers.update(headers)
    
    if data:
        req_headers["Content-Type"] = "application/x-www-form-urlencoded"
        post_data = urllib.parse.urlencode(data).encode()
        req = urllib.request.Request(full_url, data=post_data, headers=req_headers, method=method)
    else:
        req = urllib.request.Request(full_url, headers=req_headers, method=method)
    
    try:
        with _make_request(req) as response:
            content = response.read()
            
            # Handle gzip decompression
            if response.headers.get('Content-Encoding') == 'gzip':
                import gzip
                content = gzip.decompress(content)
            
            html = content.decode('utf-8', errors='replace')
            response_headers = dict(response.headers)
            
            return html, response_headers
    except Exception as e:
        err(f"Request failed: {e}")
        raise

def _get(url: str, headers: Optional[Dict] = None) -> str:
    html, _ = _request(url, headers=headers)
    return html

def _post(url: str, data: Dict, headers: Optional[Dict] = None) -> str:
    html, _ = _request(url, data=data, headers=headers)
    return html

# ── Authentication ───────────────────────────────────────────────────────────

def extract_mybb_cookies(html: str) -> Dict[str, str]:
    """Extract MyBB cookies from HTML or response headers."""
    cookies = {}
    
    # Look for mybb[XX] cookies in meta tags or JS
    mybb_cookie_pattern = r'mybb\[(\w+)\] = "([^"]+)"'
    for match in re.finditer(mybb_cookie_pattern, html):
        cookies[f"mybb[{match.group(1)}]"] = match.group(2)
    
    # Also look for standard session cookies
    session_pattern = r'(sid|session_id|mybb_session)=([^;]+)'
    for match in re.finditer(session_pattern, html, re.IGNORECASE):
        cookies[match.group(1)] = match.group(2)
    
    return cookies

def extract_logout_key(html: str) -> Optional[str]:
    """Extract logout key from page."""
    # Look for logout key in links
    pattern = r'my_post_key=([a-f0-9]+)'
    match = re.search(pattern, html)
    if match:
        return match.group(1)
    
    # Alternative pattern
    pattern = r'logout&amp;my_post_key=([a-f0-9]+)'
    match = re.search(pattern, html)
    if match:
        return match.group(1)
    
    # Look in form inputs
    pattern = r'<input type="hidden" name="my_post_key" value="([a-f0-9]+)"'
    match = re.search(pattern, html)
    if match:
        return match.group(1)
    
    return None

def login(username: str, password: str) -> bool:
    """Login to HackForums.net."""
    info(f"Logging in as {username}...")
    
    # First, get login page to extract any necessary tokens
    try:
        login_page = _get("/member.php?action=login")
    except Exception as e:
        err(f"Failed to fetch login page: {e}")
        return False
    
    # Extract any hidden form fields
    form_data = {
        "username": username,
        "password": password,
        "remember": "yes",
        "submit": "Login",
        "action": "do_login",
        "url": "",
    }
    
    # Look for my_post_key
    post_key = extract_logout_key(login_page)
    if post_key:
        form_data["my_post_key"] = post_key
    
    # Look for additional hidden inputs
    hidden_pattern = r'<input type="hidden" name="([^"]+)" value="([^"]*)"'
    for match in re.finditer(hidden_pattern, login_page):
        name, value = match.groups()
        if name not in form_data:
            form_data[name] = value
    
    # Perform login
    try:
        response_html = _post("/member.php", form_data)
    except Exception as e:
        err(f"Login request failed: {e}")
        return False
    
    # Check if login was successful
    if "Welcome back" in response_html or "Redirecting" in response_html:
        # Verify by trying to access a protected page
        try:
            index_page = _get("/index.php")
            if username.lower() in index_page.lower() or "welcome back" in index_page.lower():
                success(f"Successfully logged in as {username}")
                
                # Save cookies for later
                cfg = load_config()
                cfg["cookies"] = True
                save_config(cfg)
                
                return True
        except:
            pass
        
        # Even if we can't verify immediately, assume success
        success(f"Login successful for {username}")
        return True
    elif "Incorrect" in response_html or "failed" in response_html.lower():
        err("Invalid username or password")
        return False
    else:
        warn("Login may have succeeded, but couldn't verify")
        return True

def logout() -> bool:
    """Logout from HackForums.net."""
    info("Logging out...")
    
    # Get logout key first
    try:
        index_page = _get("/index.php")
        logout_key = extract_logout_key(index_page)
        
        if logout_key:
            _get(f"/member.php?action=logout&logoutkey={logout_key}")
        else:
            _get("/member.php?action=logout")
    except Exception as e:
        warn(f"Logout error: {e}")
    
    clear_credentials()
    ok("Logged out")
    return True

def check_auth() -> bool:
    """Check if currently authenticated."""
    try:
        html = _get("/index.php")
        # Check for login form or user-specific content
        if "Member Login" not in html and "Login" not in html:
            return True
        # Check for username in welcome message
        cfg = load_config()
        username = cfg.get("username")
        if username and username.lower() in html.lower():
            return True
    except:
        pass
    return False

def ensure_auth() -> bool:
    """Ensure user is authenticated, login if needed."""
    if check_auth():
        return True
    
    cfg = load_config()
    username = cfg.get("username")
    password = cfg.get("password")
    
    if username and password:
        info("Re-authenticating...")
        if login(username, password):
            return True
    
    err("Not authenticated. Run: hfcli auth login")
    return False

# ── Forum parsing ───────────────────────────────────────────────────────────

def parse_forum_list(html: str) -> List[Dict]:
    """Parse forum list from index page."""
    forums = []
    
    # Look for forum sections
    section_pattern = r'<td class="tcat" colspan="\d+"><strong>(.*?)</strong></td>'
    sections = re.findall(section_pattern, html)
    
    # Look for forum rows
    forum_pattern = r'<tr align="center">\s*<td class="[^"]*forumdisplay">\s*<a href="forumdisplay\.php\?fid=(\d+)[^"]*"[^>]*>(.*?)</a>\s*</td>\s*<td class="[^"]*">(.*?)</td>\s*<td class="[^"]*">(.*?)</td>\s*<td class="[^"]*">(.*?)</td>\s*</tr>'
    
    for match in re.finditer(forum_pattern, html, re.DOTALL):
        fid, name, threads, posts, last_post = match.groups()
        forums.append({
            'id': fid,
            'name': clean_text(name),
            'threads': clean_text(threads),
            'posts': clean_text(posts),
            'last_post': clean_text(last_post),
        })
    
    return forums

def parse_thread_list(html: str) -> Tuple[List[Dict], Optional[Dict]]:
    """Parse thread list from forumdisplay page."""
    threads = []
    pagination = None
    
    # Extract pagination
    page_pattern = r'<div class="pagination">.*?<span class="pages">Pages \(([^)]+)\)</span>(.*?)</div>'
    match = re.search(page_pattern, html, re.DOTALL)
    if match:
        total_pages = match.group(1)
        pagination = {'total_pages': total_pages}
    
    # Thread rows
    thread_pattern = r'<tr>\s*<td class="[^"]*">\s*(?:<span class="status">.*?</span>)?\s*<a href="showthread\.php\?tid=(\d+)" class="subject">(.*?)</a>\s*(?:<span class="author">by <a href="member\.php\?action=profile&amp;uid=\d+">(.*?)</a></span>)?\s*</td>\s*<td class="[^"]*">(.*?)</td>\s*<td class="[^"]*">(.*?)</td>\s*<td class="[^"]*">(.*?)</td>\s*</tr>'
    
    for match in re.finditer(thread_pattern, html, re.DOTALL):
        tid, title, author, replies, views, last_post = match.groups()
        
        # Check if thread is sticky or important
        is_sticky = 'sticky' in match.group(0).lower()
        
        threads.append({
            'id': tid,
            'title': clean_text(title),
            'author': clean_text(author) if author else "Unknown",
            'replies': clean_text(replies),
            'views': clean_text(views),
            'last_post': clean_text(last_post),
            'sticky': is_sticky,
        })
    
    return threads, pagination

def parse_post_content(html: str) -> List[Dict]:
    """Parse post content from showthread page."""
    posts = []
    
    # Find all post containers
    post_pattern = r'<a name="pid(\d+)"></a>\s*<div class="post">(.*?)<div class="post_control">'
    
    for match in re.finditer(post_pattern, html, re.DOTALL):
        pid, content = match.groups()
        
        # Extract author info
        author_pattern = r'<span class="largetext"><strong>(.*?)</strong></span>'
        author_match = re.search(author_pattern, content)
        author = clean_text(author_match.group(1)) if author_match else "Unknown"
        
        # Extract post date
        date_pattern = r'<span class="post_date">(.*?)</span>'
        date_match = re.search(date_pattern, content)
        post_date = clean_text(date_match.group(1)) if date_match else "Unknown"
        
        # Extract post message
        message_pattern = r'<div class="post_content">(.*?)</div>'
        message_match = re.search(message_pattern, content, re.DOTALL)
        message = clean_text(message_match.group(1)) if message_match else ""
        
        # Extract post number
        num_pattern = r'#(\d+)'
        num_match = re.search(num_pattern, content)
        post_num = num_match.group(1) if num_match else ""
        
        posts.append({
            'id': pid,
            'number': post_num,
            'author': author,
            'date': post_date,
            'content': message,
        })
    
    return posts

def parse_private_messages(html: str) -> List[Dict]:
    """Parse private messages from private.php page."""
    messages = []
    
    # Look for PM rows
    pm_pattern = r'<tr>\s*<td class="[^"]*">\s*(?:<input type="checkbox" name="pm\[\]" value="(\d+)"[^>]*>)?\s*</td>\s*<td class="[^"]*">\s*<a href="private\.php\?action=read&amp;pmid=(\d+)">(.*?)</a>\s*</td>\s*<td class="[^"]*">\s*<a href="member\.php\?action=profile&amp;uid=\d+">(.*?)</a>\s*</td>\s*<td class="[^"]*">(.*?)</td>\s*<td class="[^"]*">(.*?)</td>\s*</tr>'
    
    for match in re.finditer(pm_pattern, html, re.DOTALL):
        pmid, msg_id, subject, sender, date, status = match.groups()
        messages.append({
            'id': msg_id or pmid,
            'subject': clean_text(subject),
            'sender': clean_text(sender),
            'date': clean_text(date),
            'status': clean_text(status),
            'unread': 'unread' in status.lower(),
        })
    
    return messages

def parse_pm_content(html: str) -> Dict:
    """Parse PM content from private.php?action=read."""
    result = {
        'subject': '',
        'sender': '',
        'date': '',
        'message': '',
    }
    
    # Extract subject
    subject_pattern = r'<span class="largetext">(.*?)</span>'
    match = re.search(subject_pattern, html)
    if match:
        result['subject'] = clean_text(match.group(1))
    
    # Extract sender
    sender_pattern = r'<strong>From:</strong> <a href="member\.php\?action=profile&amp;uid=\d+">(.*?)</a>'
    match = re.search(sender_pattern, html)
    if match:
        result['sender'] = clean_text(match.group(1))
    
    # Extract date
    date_pattern = r'<strong>Sent:</strong> (.*?)</div>'
    match = re.search(date_pattern, html)
    if match:
        result['date'] = clean_text(match.group(1))
    
    # Extract message content
    message_pattern = r'<div class="post_body".*?>(.*?)</div>'
    match = re.search(message_pattern, html, re.DOTALL)
    if match:
        result['message'] = parse_bbcode(clean_text(match.group(1)))
    
    return result

def parse_user_profile(html: str, username: str) -> Dict:
    """Parse user profile information."""
    profile = {
        'username': username,
        'uid': '',
        'group': '',
        'posts': '',
        'reputation': '',
        'joined': '',
        'last_visit': '',
    }
    
    # Extract user ID
    uid_pattern = r'uid=(\d+)'
    match = re.search(uid_pattern, html)
    if match:
        profile['uid'] = match.group(1)
    
    # Extract user group
    group_pattern = r'<span class="group">(.*?)</span>'
    match = re.search(group_pattern, html)
    if match:
        profile['group'] = clean_text(match.group(1))
    
    # Extract post count
    posts_pattern = r'Posts:.*?<td class="trow1">(.*?)</td>'
    match = re.search(posts_pattern, html, re.DOTALL)
    if match:
        profile['posts'] = clean_text(match.group(1))
    
    # Extract reputation
    rep_pattern = r'Reputation:.*?<td class="trow1">(.*?)</td>'
    match = re.search(rep_pattern, html, re.DOTALL)
    if match:
        profile['reputation'] = clean_text(match.group(1))
    
    # Extract join date
    joined_pattern = r'Joined:.*?<td class="trow1">(.*?)</td>'
    match = re.search(joined_pattern, html, re.DOTALL)
    if match:
        profile['joined'] = clean_text(match.group(1))
    
    # Extract last visit
    last_pattern = r'Last Visit:.*?<td class="trow1">(.*?)</td>'
    match = re.search(last_pattern, html, re.DOTALL)
    if match:
        profile['last_visit'] = clean_text(match.group(1))
    
    return profile

def parse_search_results(html: str) -> List[Dict]:
    """Parse search results."""
    results = []
    
    # Search result pattern
    result_pattern = r'<tr>\s*<td class="[^"]*">\s*<a href="showthread\.php\?tid=(\d+)">(.*?)</a>\s*</td>\s*<td class="[^"]*">\s*<a href="member\.php\?action=profile&amp;uid=\d+">(.*?)</a>\s*</td>\s*<td class="[^"]*">(.*?)</td>\s*<td class="[^"]*">(.*?)</td>\s*</tr>'
    
    for match in re.finditer(result_pattern, html, re.DOTALL):
        tid, title, author, forum, date = match.groups()
        results.append({
            'tid': tid,
            'title': clean_text(title),
            'author': clean_text(author),
            'forum': clean_text(forum),
            'date': clean_text(date),
        })
    
    return results

# ── Commands: Authentication ─────────────────────────────────────────────────

def cmd_auth_login(args):
    """Login to HackForums.net."""
    username = args.username or input("Username: ").strip()
    password = args.password or getpass.getpass("Password: ")
    
    if login(username, password):
        save_credentials(username, password)
        ok(f"Logged in as {username}")
        
        # Save cookies to config
        cfg = load_config()
        cfg["username"] = username
        cfg["last_login"] = datetime.now().isoformat()
        save_config(cfg)
    else:
        err("Login failed")
        sys.exit(1)

def cmd_auth_logout(args):
    """Logout from HackForums.net."""
    logout()

def cmd_auth_status(args):
    """Check authentication status."""
    if check_auth():
        cfg = load_config()
        username = cfg.get("username", "Unknown")
        ok(f"Authenticated as {username}")
        if cfg.get("last_login"):
            info(f"Last login: {cfg['last_login']}")
    else:
        warn("Not authenticated")

# ── Commands: Forums ─────────────────────────────────────────────────────────

def cmd_forums_list(args):
    """List all forums."""
    if not ensure_auth():
        return
    
    info("Fetching forums...")
    try:
        html = _get("/index.php")
        forums = parse_forum_list(html)
        
        if forums:
            rows = []
            for forum in forums:
                rows.append([
                    forum['id'],
                    forum['name'][:50],
                    forum['threads'],
                    forum['posts'],
                    forum['last_post'][:30],
                ])
            table(["ID", "Forum Name", "Threads", "Posts", "Last Post"], rows)
            info(f"{len(forums)} forums found")
        else:
            warn("No forums found or failed to parse")
            
    except Exception as e:
        err(f"Failed to fetch forums: {e}")

# ── Commands: Threads ───────────────────────────────────────────────────────

def cmd_threads_list(args):
    """List threads in a forum."""
    if not ensure_auth():
        return
    
    fid = args.forum_id
    page = args.page or 1
    
    info(f"Fetching threads from forum {fid} (page {page})...")
    
    try:
        url = f"/forumdisplay.php?fid={fid}"
        if page > 1:
            url += f"&page={page}"
        
        html = _get(url)
        threads, pagination = parse_thread_list(html)
        
        if threads:
            rows = []
            for thread in threads:
                sticky_flag = _c("33", "[S]") if thread['sticky'] else "  "
                rows.append([
                    sticky_flag,
                    thread['id'],
                    thread['title'][:50],
                    thread['author'][:20],
                    thread['replies'],
                    thread['views'],
                    thread['last_post'][:25],
                ])
            table(["", "ID", "Title", "Author", "Replies", "Views", "Last Post"], rows)
            info(f"{len(threads)} threads found")
            
            if pagination:
                info(f"Page {page} of {pagination.get('total_pages', '?')}")
        else:
            info("No threads found")
            
    except Exception as e:
        err(f"Failed to fetch threads: {e}")

def cmd_threads_view(args):
    """View a thread's content."""
    if not ensure_auth():
        return
    
    tid = args.thread_id
    page = args.page or 1
    show_posts = args.posts if hasattr(args, 'posts') else 5
    
    info(f"Fetching thread {tid} (page {page})...")
    
    try:
        url = f"/showthread.php?tid={tid}"
        if page > 1:
            url += f"&page={page}"
        
        html = _get(url)
        posts = parse_post_content(html)
        
        if posts:
            # Show thread title (extract from first post)
            title_match = re.search(r'<span class="largetext">(.*?)</span>', html)
            if title_match:
                title = clean_text(title_match.group(1))
                info(_c("1", f"Thread: {title}"))
                print()
            
            # Display posts
            display_count = min(show_posts, len(posts)) if show_posts else len(posts)
            for i, post in enumerate(posts[:display_count]):
                print(_c("36", f"\n[{post['number']}] {post['author']} - {post['date']}"))
                print(_c("90", "─" * 60))
                # Truncate long content
                content_lines = post['content'].split('\n')
                max_lines = 30
                if len(content_lines) > max_lines:
                    content_lines = content_lines[:max_lines] + ["... (content truncated)"]
                for line in content_lines:
                    if len(line) > 100:
                        line = line[:97] + "..."
                    print(line)
                print()
            
            if len(posts) > display_count:
                info(f"Showing {display_count} of {len(posts)} posts. Use --posts to show more.")
        else:
            info("No posts found in this thread")
            
    except Exception as e:
        err(f"Failed to fetch thread: {e}")

# ── Commands: Posts ─────────────────────────────────────────────────────────

def cmd_posts_search(args):
    """Search for posts."""
    if not ensure_auth():
        return
    
    query = args.query
    if not query:
        query = input("Search query: ").strip()
    
    if not query:
        err("No search query provided")
        return
    
    info(f"Searching for: {query}")
    
    try:
        # Perform search
        search_data = {
            "keywords": query,
            "action": "do_search",
            "postthread": "1",
            "forum": "1",
            "showposts": "1",
        }
        
        # Get search page first for any tokens
        search_page = _get("/search.php")
        post_key = extract_logout_key(search_page)
        if post_key:
            search_data["my_post_key"] = post_key
        
        results_html = _post("/search.php", search_data)
        
        # Check if we got results or need to follow redirect
        if "Your search didn't match any documents" in results_html:
            info("No results found")
            return
        
        # Parse results
        results = parse_search_results(results_html)
        
        if results:
            rows = []
            for result in results[:20]:  # Limit to 20 results
                rows.append([
                    result['tid'],
                    result['title'][:50],
                    result['author'][:20],
                    result['forum'][:25],
                    result['date'][:20],
                ])
            table(["Thread ID", "Title", "Author", "Forum", "Date"], rows)
            info(f"Found {len(results)} results (showing first 20)")
        else:
            info("No results found or failed to parse")
            
    except Exception as e:
        err(f"Search failed: {e}")

def cmd_posts_new(args):
    """Check for new posts."""
    if not ensure_auth():
        return
    
    info("Checking for new posts...")
    
    try:
        html = _get("/search.php?action=getnew")
        
        # Parse new posts
        results = parse_search_results(html)
        
        if results:
            rows = []
            for result in results[:30]:
                rows.append([
                    result['tid'],
                    result['title'][:50],
                    result['author'][:20],
                    result['forum'][:25],
                    result['date'][:20],
                ])
            table(["Thread ID", "Title", "Author", "Forum", "Date"], rows)
            info(f"Found {len(results)} new posts")
        else:
            info("No new posts found")
            
    except Exception as e:
        err(f"Failed to fetch new posts: {e}")

# ── Commands: Private Messages ──────────────────────────────────────────────

def cmd_pm_list(args):
    """List private messages."""
    if not ensure_auth():
        return    
    folder = args.folder or "inbox"
    page = args.page or 1
    
    info(f"Fetching {folder} (page {page})...")
    
    try:
        url = "/private.php"
        if folder == "sent":
            url += "?folder=sent"
        elif page > 1:
            url += f"?page={page}"
        
        html = _get(url)
        messages = parse_private_messages(html)
        
        if messages:
            rows = []
            for msg in messages:
                unread = _c("32", "✓") if msg['unread'] else " "
                rows.append([
                    unread,
                    msg['id'],
                    msg['subject'][:50],
                    msg['sender'][:20],
                    msg['date'][:20],
                    msg['status'][:10],
                ])
            table(["", "ID", "Subject", "From", "Date", "Status"], rows)
            info(f"{len(messages)} messages in {folder}")
        else:
            info(f"No messages in {folder}")
            
    except Exception as e:
        err(f"Failed to fetch messages: {e}")

def cmd_pm_read(args):
    """Read a private message."""
    if not ensure_auth():
        return
    
    pmid = args.message_id
    
    info(f"Fetching message {pmid}...")
    
    try:
        html = _get(f"/private.php?action=read&pmid={pmid}")
        message = parse_pm_content(html)
        
        if message['subject']:
            print(_c("1", f"\nSubject: {message['subject']}"))
            print(_c("36", f"From: {message['sender']}"))
            print(_c("90", f"Date: {message['date']}"))
            print(_c("90", "─" * 60))
            print(message['message'])
            print()
            
            # Mark as read if needed
            if not check_auth():
                pass
        else:
            warn("Message not found or inaccessible")
            
    except Exception as e:
        err(f"Failed to read message: {e}")

def cmd_pm_send(args):
    """Send a private message."""
    if not ensure_auth():
        return
    
    to = args.to
    subject = args.subject
    message = args.message
    
    if not to:
        to = input("To (username): ").strip()
    if not subject:
        subject = input("Subject: ").strip()
    if not message:
        info("Enter message (Ctrl+D on new line to finish):")
        lines = []
        try:
            while True:
                line = input()
                lines.append(line)
        except EOFError:
            pass
        message = "\n".join(lines)
    
    if not all([to, subject, message]):
        err("Missing required fields")
        return
    
    info(f"Sending PM to {to}...")
    
    try:
        # Get new PM page for token
        pm_page = _get("/private.php?action=send")
        post_key = extract_logout_key(pm_page)
        
        pm_data = {
            "action": "do_send",
            "subject": subject,
            "message": message,
            "recipients": to,
            "options": ["savecopy"],
            "pmid": "",
            "do": "send",
        }
        
        if post_key:
            pm_data["my_post_key"] = post_key
        
        response = _post("/private.php", pm_data)
        
        if "Your message has been sent" in response:
            success("Message sent successfully")
        elif "did not exist" in response.lower():
            err(f"User '{to}' does not exist")
        elif "too many" in response.lower():
            warn("Rate limited - please wait before sending more messages")
        else:
            warn("Message may have been sent, but couldn't verify")
            
    except Exception as e:
        err(f"Failed to send message: {e}")

# ── Commands: User Profile ──────────────────────────────────────────────────

def cmd_user_profile(args):
    """View user profile."""
    if not ensure_auth():
        return
    
    username = args.username
    if not username:
        username = input("Username: ").strip()
    
    if not username:
        err("No username provided")
        return
    
    info(f"Fetching profile for {username}...")
    
    try:
        # First, find user ID
        search_html = _get(f"/member.php?action=search&username={urllib.parse.quote(username)}")
        
        # Look for profile link
        profile_pattern = rf'member\.php\?action=profile&amp;uid=(\d+).*?{re.escape(username)}'
        match = re.search(profile_pattern, search_html, re.IGNORECASE)
        
        if not match:
            # Try direct profile page
            html = _get(f"/member.php?action=profile&username={urllib.parse.quote(username)}")
        else:
            uid = match.group(1)
            html = _get(f"/member.php?action=profile&uid={uid}")
        
        profile = parse_user_profile(html, username)
        
        if profile['uid']:
            print(_c("1", f"\nProfile: {profile['username']} (ID: {profile['uid']})"))
            print(_c("90", "─" * 50))
            info(f"Group     : {profile['group']}")
            info(f"Posts     : {profile['posts']}")
            info(f"Reputation: {profile['reputation']}")
            info(f"Joined    : {profile['joined']}")
            info(f"Last Visit: {profile['last_visit']}")
        else:
            warn("User not found")
            
    except Exception as e:
        err(f"Failed to fetch profile: {e}")

# ── Arg parser ────────────────────────────────────────────────────────────────

def build_parser():
    p = argparse.ArgumentParser(
        prog="hfcli",
        description="HackForums.net CLI - Command-line interface for HackForums.net",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=r"""
Examples:
  # Authentication
  hfcli auth login                          # Login with username/password
  hfcli auth login --user johndoe --pass secret
  hfcli auth logout                         # Logout
  hfcli auth status                         # Check login status

  # Browse forums
  hfcli forums list                         # List all forums
  hfcli threads list --forum 52             # List threads in forum 52
  hfcli threads view --thread 12345         # View thread content
  hfcli threads view --thread 12345 --posts 10  # Show first 10 posts

  # Search and browse
  hfcli posts search --query "bug bounty"   # Search for posts
  hfcli posts new                           # Check for new posts

  # Private messages
  hfcli pm list                             # List inbox messages
  hfcli pm list --folder sent               # List sent messages
  hfcli pm read --id 1234                   # Read message 1234
  hfcli pm send --to johndoe --subject "Hello" --message "Hi there"

  # User info
  hfcli user profile --username johndoe     # View user profile

  # Pagination
  hfcli threads list --forum 52 --page 2    # Page 2 of threads
  hfcli threads view --thread 12345 --page 3  # Page 3 of thread
""")

    sub = p.add_subparsers(dest="cmd", help="Commands")

    # ── Authentication ────────────────────────────────────────────────────────
    auth = sub.add_parser("auth", help="Authentication commands")
    auth_sub = auth.add_subparsers(dest="auth_action")
    
    login_p = auth_sub.add_parser("login", help="Login to HackForums.net")
    login_p.add_argument("--username", "-u", help="Username")
    login_p.add_argument("--password", "-p", help="Password")
    
    auth_sub.add_parser("logout", help="Logout")
    auth_sub.add_parser("status", help="Check authentication status")

    # ── Forums ────────────────────────────────────────────────────────────────
    forums = sub.add_parser("forums", help="Forum browsing")
    forums_sub = forums.add_subparsers(dest="forums_action")
    forums_sub.add_parser("list", help="List all forums")

    # ── Threads ───────────────────────────────────────────────────────────────
    threads = sub.add_parser("threads", help="Thread management")
    threads_sub = threads.add_subparsers(dest="threads_action")
    
    tl = threads_sub.add_parser("list", help="List threads in a forum")
    tl.add_argument("--forum", "-f", dest="forum_id", required=True, help="Forum ID")
    tl.add_argument("--page", "-p", type=int, help="Page number")
    
    tv = threads_sub.add_parser("view", help="View a thread")
    tv.add_argument("--thread", "-t", dest="thread_id", required=True, help="Thread ID")
    tv.add_argument("--page", "-p", type=int, help="Page number")
    tv.add_argument("--posts", "-n", type=int, help="Number of posts to show")

    # ── Posts ─────────────────────────────────────────────────────────────────
    posts = sub.add_parser("posts", help="Post operations")
    posts_sub = posts.add_subparsers(dest="posts_action")
    
    ps = posts_sub.add_parser("search", help="Search posts")
    ps.add_argument("--query", "-q", help="Search query")
    
    posts_sub.add_parser("new", help="View new posts")

    # ── Private Messages ──────────────────────────────────────────────────────
    pm = sub.add_parser("pm", help="Private messages")
    pm_sub = pm.add_subparsers(dest="pm_action")
    
    pml = pm_sub.add_parser("list", help="List private messages")
    pml.add_argument("--folder", "-f", choices=["inbox", "sent"], default="inbox", help="Message folder")
    pml.add_argument("--page", "-p", type=int, help="Page number")
    
    pmr = pm_sub.add_parser("read", help="Read a private message")
    pmr.add_argument("--id", "-i", dest="message_id", required=True, help="Message ID")
    
    pms = pm_sub.add_parser("send", help="Send a private message")
    pms.add_argument("--to", "-t", help="Recipient username")
    pms.add_argument("--subject", "-s", help="Message subject")
    pms.add_argument("--message", "-m", help="Message content")

    # ── User Profile ──────────────────────────────────────────────────────────
    user = sub.add_parser("user", help="User operations")
    user_sub = user.add_subparsers(dest="user_action")
    
    up = user_sub.add_parser("profile", help="View user profile")
    up.add_argument("--username", "-u", help="Username")

    return p

# ── Dispatch ──────────────────────────────────────────────────────────────────

def main():
    parser = build_parser()
    args = parser.parse_args()
    
    if not args.cmd:
        parser.print_help()
        return
    
    # Command dispatch
    if args.cmd == "auth":
        if args.auth_action == "login":
            cmd_auth_login(args)
        elif args.auth_action == "logout":
            cmd_auth_logout(args)
        elif args.auth_action == "status":
            cmd_auth_status(args)
        else:
            parser.parse_args(["auth", "--help"])
    
    elif args.cmd == "forums":
        if args.forums_action == "list":
            cmd_forums_list(args)
        else:
            parser.parse_args(["forums", "--help"])
    
    elif args.cmd == "threads":
        if args.threads_action == "list":
            cmd_threads_list(args)
        elif args.threads_action == "view":
            cmd_threads_view(args)
        else:
            parser.parse_args(["threads", "--help"])
    
    elif args.cmd == "posts":
        if args.posts_action == "search":
            cmd_posts_search(args)
        elif args.posts_action == "new":
            cmd_posts_new(args)
        else:
            parser.parse_args(["posts", "--help"])
    
    elif args.cmd == "pm":
        if args.pm_action == "list":
            cmd_pm_list(args)
        elif args.pm_action == "read":
            cmd_pm_read(args)
        elif args.pm_action == "send":
            cmd_pm_send(args)
        else:
            parser.parse_args(["pm", "--help"])
    
    elif args.cmd == "user":
        if args.user_action == "profile":
            cmd_user_profile(args)
        else:
            parser.parse_args(["user", "--help"])
    
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
