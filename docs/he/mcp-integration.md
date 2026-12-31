# חבר את ה־Agent שלך (MCP) — T54 x402

[English](../mcp-integration.md) | עברית

מדריך זה מראה כיצד לחבר את **Cursor**, **Claude Desktop**, או כל לקוח שתומך ב־MCP, לשרת ה־stdio בשם **Swarm T54 x402** שנמצא במאגר הזה. השרת חושף כלים מבוססי OpenAPI שקוראים ל־HTTP API של **T54 seller** שלך; כשמתקבלת תשובת **402**, הוא משתמש ב־**`x402_broker_client`** כדי לשלם את החשבונית (‏mock, ‏XRPL testnet/mainnet, ‏Xaman או Base USDC — בהתאם ל־`.env` שלך).

**Stellar mainnet x402 sidecar** הוא host נפרד, ולא כלי על שרת ה־MCP הזה: `https://stellar.agentic-swarm-marketplace.com` (`stellar:pubnet`, ‏Circle USDC, עמלו‏t בספונסור של [Rail402 mainnet](https://mainnet.rail402.dev)). קטלוג: `https://stellar.agentic-swarm-marketplace.com/.well-known/x402.json`. דף לאנשים: [https://www.agentic-swarm-marketplace.com/stellar/](https://www.agentic-swarm-marketplace.com/stellar/).

**דרוש לך clone מקומי** של [agentic-crypto-swarm-prototype](https://github.com/Hobie1Kenobi/agentic-crypto-swarm-prototype) — תהליך ה־MCP מריץ Python מהמכונה שלך וקורא את `.env` עבור כתובת ה־seller ומצב ה־broker.

## 1. דרישות מוקדמות

- **Python 3.12+** ב־PATH (הימנע מ־stub של Windows Store; השתמש בהתקנה אמיתית או ב־`py` launcher).
- תלויות (מינימליות): `pip install "mcp[cli]" pyyaml python-dotenv` ומכל נוסף שה־checkout שלך צריך עבור `x402_broker_client` (ראה את `packages/` של המאגר).
- **כתובת Seller**: הגדר את `T54_SELLER_PUBLIC_BASE_URL` ב־`.env` ל־origin הציבורי שמגיש את נתיבי T54 (production: `https://api.agentic-swarm-marketplace.com/t54`). הערכים הציבוריים הנוכחיים מופיעים ב־[endpoints.json](https://www.agentic-swarm-marketplace.com/endpoints.json) אחרי שתריץ `npm run docs:sync-endpoints` ממכונה מוגדרת.

Preflight (בלי stdio):

```bash
python scripts/mcp_server.py --check
```

Dry-run (בלי תשלום אמיתי):

```bash
set X402_MCP_DRY_RUN=1
```

(Unix: `export X402_MCP_DRY_RUN=1`)

אופציונלי: `SWARM_MCP_PYTHON=C:\Path\To\python.exe` אם Cursor חייב להשתמש ב־interpreter ספציפי ב־Windows.

## 2. ‏Cursor (MCP של הפרויקט)

**קובץ:** `.cursor/mcp.json` בשורש המאגר (או שלב בתוך הגדרת ה־MCP של המשתמש שלך בלי לשכפל את שם ה־server עצמו).

**Windows (מומלץ במאגר הזה):**‏ PowerShell launcher בוחר ב־`python` אמיתי, מבצע `cd` לשורש המאגר, ומריץ את `mcp_server.py` ללא buffering.

```json
{
  "mcpServers": {
    "swarm-t54-x402": {
      "command": "powershell",
      "args": [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "${workspaceFolder}/scripts/run-mcp-t54.ps1"
      ]
    }
  }
}
```

**macOS / Linux (דוגמה):** אם לא משתמשים ב־`scripts/run-mcp-t54.ps1`, כוון את `command` אל ה־Python ואל ה־script שלך (כוון את הנתיבים בהתאם):

```json
{
  "mcpServers": {
    "swarm-t54-x402": {
      "command": "/usr/local/bin/python3.12",
      "args": ["-u", "${workspaceFolder}/scripts/mcp_server.py"],
      "cwd": "${workspaceFolder}"
    }
  }
}
```

טען מחדש את החלון אחרי עריכה: **Developer: Reload Window**.

## 3. ‏Claude Desktop

ערוך את קובץ ההגדרות של Claude (המיקום משתנה לפי מערכת ההפעלה; חפש `claude_desktop_config.json`) והוסף רשומת `mcpServers` עם **נתיבים מוחלטים** ל־clone שלך — Claude לא מרחיב את `${workspaceFolder}`.

דוגמה לצורה:

```json
{
  "mcpServers": {
    "swarm-t54-x402": {
      "command": "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe",
      "args": [
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "D:\\path\\to\\agentic-crypto-swarm-prototype\\scripts\\run-mcp-t54.ps1"
      ]
    }
  }
}
```

או קרא ל־`python.exe` + `scripts/mcp_server.py` עם `"cwd"` מוגדר לשורש המאגר.

הפעל מחדש את Claude Desktop אחרי השמירה.

## 4. מה מקבלים

- **Resource:** `openapi://agentic-swarm-t54-skus` — ‏OpenAPI YAML גולמי.
- **Tools:** `t54_list_operations`, `t54_x402_request`, וכלי אחד לכל operation id (לדוגמה `t54_airdropIntelligence`).
- התנהגות: קריאת כלי ← בקשת HTTP ← **402** ← ה־broker משלם ← retry ← תוצאת JSON חוזרת למודל.

## 5. ‏Remote SSE (Agent.ai, ‏HTTPS)

לקוחות מתארחים (לדוגמה **Agent.ai → Connections → MCP → Add MCP Server**) צריכים **כתובת HTTPS** לשרת MCP שמשתמש ב־**SSE**, לא ב־stdio. המאגר הזה מריץ **FastMCP** עם `transport=sse` (Starlette + uvicorn).

**1. הפעל את תהליך ה־SSE** (מתחבר ל־localhost בלבד):

```bash
npm run mcp:t54:sse
```

או: `python scripts/mcp_server.py --transport sse --host 127.0.0.1 --port 9051`  
(שינוי עם `X402_MCP_SSE_HOST` / `X402_MCP_SSE_PORT`.)

**2. שים HTTPS מולו** (בחר אחד):

- **Unified Caddy** (`:9080`) ממפה את **`/mcp/sse` ואת `/mcp/messages/*`** ← `127.0.0.1:9051` (הקידומת מוסרת); **`/mcp`** מדויק ← Streamable HTTP על **`127.0.0.1:9052`** (ראה `scripts/reverse-proxy/Caddyfile`). הפעל את Caddy ואת מערכות האפליקציה שלך, ואז כוון את **Cloudflare Tunnel** או **ngrok** אל `:9080` (אותו דבר כמו נתיבי T54/Base שלך).
- נקודות קצה ציבוריות על אפליקציית ה־MCP:
  - **SSE stream:** `https://<your-public-host>/mcp/sse`
  - **Messages:** `https://<your-public-host>/mcp/messages/`

**3. ‏Agent.ai:** ב־**Add MCP Server**, השתמש בכתובת ה־**SSE** שהלקוח שלך מצפה לה — בדרך כלל **`https://<host>/mcp/sse`** (אם המוצר מבקש כתובת יחידה, נסה קודם את זו; חלק מה־UIs רוצים את בסיס ה־`/mcp` — עקוב אחרי תווית השדה שלהם).

**4. רשום את הכתובת ב־discovery:** עם ה־tunnel של **`unified`** מ־ngrok (← **9080**), הרץ את **`npm run t54:sync-ngrok-env`** או את **`npm run sync:ngrok-all`** — זה מגדיר את **`MCP_SSE_PUBLIC_URL=https://<host>/mcp`** ומעדכן את **`docs/endpoints.json`** (אותו דבר כמו להגדיר ידנית את `MCP_SSE_PUBLIC_URL`, ואז `npm run docs:sync-endpoints`). אם שם ה־hostname של ה־tunnel השתנה אחרי הפעלה מחדש, הרץ שוב את אותו sync כדי ש־Agent.ai ו־Pages יישארו מסונכרנים.

**רמת ה־free של ngrok:** חלק מלקוחות ה־MCP המרוחקים מקבלים דף אינטרסטישיאל HTML במקום SSE; ייתכן שיידרש ngrok בתשלום, Cloudflare Tunnel, או קדמת HTTPS אחרת בלי הדף הזה עבור Agent.ai.

**אבטחה:** לתהליך ה־MCP אין מפתח API מובנה; כל אחד שמסוגל להגיע לכתובת יכול לקרוא לכלים (ולפעיל זרימות x402 אם סביבת ה־broker שלך מאפשרת זאת). מועדף: **tunnel + Access**, רשימות IP מורשות (IP allowlists), או הרצה בזמן בדיקות בלבד.

**הפורט כבר בשימוש (Windows `WinError 10048`):** תהליך אחר קשור לאותו פורט (לרוב Python ששרד מהפעלת MCP קודמת). או עצור אותו — `netstat -ano | findstr :9051` ואז `taskkill /PID <pid> /F` — או הגדר את **`X402_MCP_SSE_PORT`** (ואת פורט ה־`reverse_proxy` של **Caddy**) לפורט פנוי.

## 6. ‏Streamable HTTP (כתובת ישירה; ‏Glama)

ה־proxy המארח של Smithery נסגר ב־**2026-10-31**. אל תשתמש ב־`*.run.tools`, `server.smithery.ai`, או `@smithery/cli`. התחבר ל־host ה־API ישירות.

**ראשי (Streamable HTTP):** `https://api.agentic-swarm-marketplace.com/mcp`  
**משני (SSE):** `https://api.agentic-swarm-marketplace.com/mcp/sse` (לקוחות שולחים POST ל־`/mcp/messages/`)

Directories שמצפים ל־**Streamable HTTP** (לא SSE) משתמשים ב־**`POST https://<host>/mcp`** עם JSON-RPC (`initialize` וכו′). זה דורש את חבילת ה־`mcp` של Python בגרסה **1.23 ומעלה** ותהליך מקומי **שני** על פורט **9052**:

```bash
npm run mcp:t54:streamable-http
```

הרץ את זה **במקביל** ל־`npm run mcp:t54:sse` כשמשמשים ב־proxy המאוחד. כתובת ציבורית לregistries: **`https://<your-host>/mcp`**.

## 7. התקנה "בשורת אחת" ציבורית (עתיד)

Wrapper קטן בסגנון **`npx`** או **`uvx`** שלא מוריד דבר סודי אלא מצביע על כתובת ה־seller הציבורית **שלך** — עדיין לא פורסם במאגר הזה. עד אז, צדדים שלישיים צריכים לclone את המאגר, להגדיר `.env`, ולהשתמש ב־JSON שלמעלה. כשיהיה לקוח ארוז, הוא יקושר מ־[llms.txt](https://www.agentic-swarm-marketplace.com/llms.txt) ומהדף הזה.

## 8. קבצי discovery קשורים

| קובץ | כתובת |
|------|-----|
| סקירת אתר לקריאת מכונה | https://www.agentic-swarm-marketplace.com/llms.txt |
| מקורות seller חיים | https://www.agentic-swarm-marketplace.com/endpoints.json |
| discovery ‏Stellar x402 | https://stellar.agentic-swarm-marketplace.com/.well-known/x402.json |
| דף Stellar לאנשים | https://www.agentic-swarm-marketplace.com/stellar/ |
| ‏T54 OpenAPI (גולמי) | https://raw.githubusercontent.com/Hobie1Kenobi/agentic-crypto-swarm-prototype/master/documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml |
