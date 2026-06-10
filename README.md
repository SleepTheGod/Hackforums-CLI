# HFCLI - HackForums.net Terminal Client

**Browse HackForums.net from your command line like a true operator**

[![Python Version](https://img.shields.io/badge/python-3.8+-blue.svg)]()
[![License](https://img.shields.io/badge/license-MIT-green.svg)]()
[![Status](https://img.shields.io/badge/status-stable-brightgreen.svg)]()

---

## What Is This

HFCLI brings the full HackForums.net experience straight to your terminal. No browser tabs, no mouse clicks, no distractions. Just pure keyboard-driven forum browsing that makes you feel like you're in a 90s hacker movie.

**Real terminal energy. No bloat. Just speed.**

---

## Why Use HFCLI

**Lightning Fast**  
Navigate forums, read threads, and check messages instantly. No waiting for page loads or JavaScript execution.

**Keyboard Only**  
Stay in the terminal. Everything works with simple commands. Your workflow stays uninterrupted.

**Resource Light**  
Runs on anything from a Raspberry Pi to a cloud instance. Uses minimal RAM and CPU.

**Privacy Focused**  
No tracking pixels. No analytics. No extra connections. Just you and the forum.

**Works Over SSH**  
Manage your HackForums presence from any server anywhere. Perfect for remote work.

**Scriptable**  
Pipe output to other tools. Automate your forum interactions. Build your own workflows.

---

## Installation

**One line install**

```bash
pip install hfcli
```

**Or clone and run**

```bash
git clone https://github.com/SleepTheGod/Hackforums-CLI
cd Hackforums-CLI
pip install -e .
```

**Manual install**

```bash
curl -o hfcli.py https://raw.githubusercontent.com/SleepTheGod/Hackforums-CLI/main/hfcli.py
chmod +x hfcli.py
./hfcli.py
```

**Requirements**  
Python 3.8 or higher. No external dependencies needed. Works on Linux, macOS, WSL, and any Unix-like system.

---

## Quick Start Guide

**Login to your account**

```bash
hfcli auth login
```

Enter your username and password. Credentials are stored locally in `~/.config/hfcli/config.json` with secure permissions (600).

**Check your status**

```bash
hfcli auth status
```

**Browse all forums**

```bash
hfcli forums list
```

See every forum with its ID, thread count, post count, and latest activity.

**View threads in a forum**

```bash
hfcli threads list --forum 52
```

Replace 52 with any forum ID from the list command.

**Read a thread**

```bash
hfcli threads view --thread 12345
```

See the first 5 posts. Add `--posts 20` to show more.

**Search for content**

```bash
hfcli posts search --query "bug bounty"
```

**Check new posts since your last visit**

```bash
hfcli posts new
```

**Manage private messages**

```bash
hfcli pm list                    # View inbox
hfcli pm read --id 1234          # Read specific message
hfcli pm send --to johndoe --subject "Hello" --message "Hi there"
```

**View user profiles**

```bash
hfcli user profile --username johndoe
```

---

## Command Reference

### Authentication

| Command | Description |
|---------|-------------|
| `hfcli auth login` | Log into your account |
| `hfcli auth logout` | Log out and clear session |
| `hfcli auth status` | Check if you are logged in |

### Forum Browsing

| Command | Description |
|---------|-------------|
| `hfcli forums list` | Display all accessible forums |

### Thread Operations

| Command | Description |
|---------|-------------|
| `hfcli threads list --forum ID` | Show threads in a forum |
| `hfcli threads list --forum ID --page 2` | Paginate through threads |
| `hfcli threads view --thread ID` | Read thread content |
| `hfcli threads view --thread ID --posts 10` | Control how many posts to show |

### Post Operations

| Command | Description |
|---------|-------------|
| `hfcli posts search --query "text"` | Find posts matching query |
| `hfcli posts new` | View unread posts |

### Private Messages

| Command | Description |
|---------|-------------|
| `hfcli pm list` | Show inbox messages |
| `hfcli pm list --folder sent` | View sent messages |
| `hfcli pm read --id MSGID` | Display message content |
| `hfcli pm send --to USER --subject "..." --message "..."` | Send new message |

### User Information

| Command | Description |
|---------|-------------|
| `hfcli user profile --username USER` | View user statistics and info |

---

## Advanced Usage

**Environment Variables**

```bash
export HF_DEBUG=1              # Enable debug output
export HF_CONFIG_DIR=/custom/path  # Use custom config location
```

**Pipe Friendly**

```bash
hfcli threads list --forum 52 | grep "interesting"
hfcli pm list | jq '.'         # JSON output coming soon
```

**Session Persistence**

Your session stays active across commands. Login once and HFCLI remembers your credentials securely.

**Proxy Support**

```bash
export HTTP_PROXY=http://proxy:8080
export HTTPS_PROXY=https://proxy:8080
hfcli auth login
```

**Custom User Agent**

Edit the script to change `USER_AGENT` variable if needed for specific access.

---

## Directory Structure

```
~/.config/hfcli/
├── config.json    # Stored credentials and settings (permissions 600)
└── cookies.json   # Session cookies for persistence
```

All files are created automatically on first login.

---

## Security Notes

**Credentials Storage**  
Passwords are stored in plain text in your home directory. For production use, consider:

- Using environment variables instead of saved credentials
- Encrypting your home directory
- Using a password manager with your own integration

**Session Management**  
Cookies are saved to maintain login state. These can be used to access your account. Protect your config directory.

**Best Practices**  
- Run `hfcli auth logout` when finished on shared systems
- Never commit your config directory to version control
- Use `--password` flag carefully as it shows in process lists

---

## Troubleshooting

**Login fails repeatedly**

- Check your username and password on the website first
- Ensure your account is not locked or banned
- Try logging in through a browser to verify access

**Cannot fetch forums or threads**

- Check your internet connection
- Verify HackForums.net is accessible
- Run with `HF_DEBUG=1` to see detailed error output

**Session expires too quickly**

- Edit the script and increase `REQUEST_TIMEOUT` if needed
- Use `hfcli auth status` before long operations

**Parsing errors or missing content**

- HackForums may have updated their HTML structure
- Open an issue on GitHub with the affected page URL

---

## Building From Source

```bash
git clone https://github.com/SleepTheGod/Hackforums-CLI
cd Hackforums-CLI
python -m venv venv
source venv/bin/activate
pip install -e .
```

**Run tests**

```bash
python -m pytest tests/   # Coming soon
```

---

## Contributing

Pull requests welcome. Areas needing improvement:

- Post creation and editing
- Thread creation
- Reputation management
- JSON output mode for scripting
- More robust HTML parsing
- Attachment handling
- Search result filtering
- Rate limiting improvements

**Development Setup**

```bash
git clone https://github.com/SleepTheGod/Hackforums-CLI
cd Hackforums-CLI
pip install black flake8 pytest
black hfcli.py
flake8 hfcli.py
```

---

## Known Limitations

- Cannot create new threads yet
- No post editing or deletion
- Reputation actions not implemented
- Attachments not downloadable
- Search results limited to first page
- No support for two-factor authentication
- PM drafts not supported

---

## Roadmap

**Version 1.1**
- Thread creation
- Post replies

**Version 1.2**
- JSON output mode
- Better error handling

**Version 1.3**
- Reputation system
- Attachment download

**Version 2.0**
- Full CRUD operations
- Plugin system
- Custom filters

---

## Legal

This tool is for legitimate use only. Use responsibly. The author is not responsible for any misuse or violations of HackForums.net terms of service.

---

## Credits

Created by [SleepTheGod](https://github.com/SleepTheGod)

Inspired by the need for terminal-based forum browsing without modern web bloat.

---

## License

MIT License - do whatever you want with the code. Just be cool.

---

**Get Started Now**

```bash
pip install hfcli && hfcli auth login
```

**Join the discussion**  
GitHub Issues: [https://github.com/SleepTheGod/Hackforums-CLI/issues](https://github.com/SleepTheGod/Hackforums-CLI/issues)

---

*Because the terminal is where real work happens*
