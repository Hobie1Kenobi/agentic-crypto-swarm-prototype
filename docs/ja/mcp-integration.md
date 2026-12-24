# エージェントを接続する（MCP）— T54 x402

このガイドは、**Cursor**、**Claude Desktop**、または MCP 対応のあらゆるクライアントを、本リポジトリの **Swarm T54 x402** stdio サーバーに接続する方法を示す。サーバーは OpenAPI ドリブンのツールを公開し、あなたの **T54 セラー** HTTP API を呼び出す。**402** では **`x402_broker_client`** を使って請求書を支払う（モック、XRPL テストネット/メインネット、Xaman、または Base USDC — `.env` 次第）。

**Stellar メインネット x402 サイドカー**は別のホストであり、この MCP サーバーのツールではない：`https://stellar.agentic-swarm-marketplace.com`（`stellar:pubnet`、Circle USDC、手数料は [Rail402 メインネット](https://mainnet.rail402.dev)がスポンサー）。カタログ：`https://stellar.agentic-swarm-marketplace.com/.well-known/x402.json`。人間用ページ：[https://www.agentic-swarm-marketplace.com/stellar/](https://www.agentic-swarm-marketplace.com/stellar/)。

**ローカルクローンが必要**：[agentic-crypto-swarm-prototype](https://github.com/Hobie1Kenobi/agentic-crypto-swarm-prototype) — MCP プロセスはあなたのマシンから Python を実行し、セラー URL とブローカーモードのために `.env` を読む。

## 1. 前提条件

- PATH 上の **Python 3.12+**（Windows Store のスタブを避け、実インストールまたは `py` ランチャーを使う）。
- 依存関係（最小）：`pip install "mcp[cli]" pyyaml python-dotenv`、および `x402_broker_client` にあなたのチェックアウトが必要なもの（リポジトリ `packages/` を参照）。
- **セラー URL**：`.env` の `T54_SELLER_PUBLIC_BASE_URL` を T54 ルートを提供する公共オリジンに設定（本番：`https://api.agentic-swarm-marketplace.com/t54`）。現在の公共値は、設定済みマシンから `npm run docs:sync-endpoints` を実行した後の [endpoints.json](https://www.agentic-swarm-marketplace.com/endpoints.json) に一覧化される。

プリフライト（stdio なし）：

```bash
python scripts/mcp_server.py --check
```

ドライラン（実際の支払いなし）：

```bash
set X402_MCP_DRY_RUN=1
```

（Unix：`export X402_MCP_DRY_RUN=1`）

任意：Windows で Cursor が特定インタープリタを使う必要がある場合 `SWARM_MCP_PYTHON=C:\Path\To\python.exe`。

## 2. Cursor（プロジェクト MCP）

**ファイル：** リポジトリルートの `.cursor/mcp.json`（または同じサーバー名を重複させずにユーザー MCP 設定へマージ）。

**Windows（本リポジトリ推奨）：** PowerShell ランチャーが実 `python` を選び、リポジトリルートに `cd` し、`mcp_server.py` をアンバッファで実行する。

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

**macOS / Linux（例）：** `scripts/run-mcp-t54.ps1` を使わない場合、`command` をあなたの Python とスクリプトに向ける（パスを調整）：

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

編集後ウィンドウをリロード：**Developer: Reload Window**。

## 3. Claude Desktop

Claude の設定ファイル（位置は OS で異なる；`claude_desktop_config.json` を検索）を編集し、クローンの**絶対パス**を持つ `mcpServers` エントリを追加する — Claude は `${workspaceFolder}` を展開しない。

例の形：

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

または `python.exe` + `scripts/mcp_server.py` を呼び、`"cwd"` をリポジトリルートに設定する。

保存後 Claude Desktop を再起動。

## 4. 得られるもの

- **リソース：** `openapi://agentic-swarm-t54-skus` — 生 OpenAPI YAML。
- **ツール：** `t54_list_operations`、`t54_x402_request`、およびオペレーション id ごとのツール（例 `t54_airdropIntelligence`）。
- 挙動：ツール呼び出し → HTTP リクエスト → **402** → ブローカーが支払う → リトライ → JSON 結果をモデルへ。

## 5. リモート SSE（Agent.ai、HTTPS）

ホスティングクライアント（例 **Agent.ai → Connections → MCP → Add MCP Server**）には stdio でなく **SSE** を使う MCP サーバーへの **HTTPS URL** が必要。本リポジトリは `transport=sse`（Starlette + uvicorn）で **FastMCP** を動かす。

**1. SSE プロセスを起動**（localhost のみバインド）：

```bash
npm run mcp:t54:sse
```

または：`python scripts/mcp_server.py --transport sse --host 127.0.0.1 --port 9051`
（`X402_MCP_SSE_HOST` / `X402_MCP_SSE_PORT` で上書き。）

**2. 前に HTTPS を置く**（一つ選ぶ）：

- **Unified Caddy**（`:9080`）が **`/mcp/sse` と `/mcp/messages/*`** → `127.0.0.1:9051`（プレフィックス除去）、正確な **`/mcp`** → **`127.0.0.1:9052`** の Streamable HTTP（`scripts/reverse-proxy/Caddyfile`）。Caddy + アプリスタックを起動し、**Cloudflare Tunnel** または **ngrok** を `:9080` に向ける（T54/Base ルートと同じ）。
- MCP アプリの公共エンドポイント：
  - **SSE ストリーム：** `https://<your-public-host>/mcp/sse`
  - **メッセージ：** `https://<your-public-host>/mcp/messages/`

**3. Agent.ai：** **Add MCP Server** でクライアントが期待する **SSE** URLを使う — 通常 **`https://<host>/mcp/sse`**（単一 URL を尋ねられる製品はまずそれを試す；一部 UI は `/mcp` ベースを望む — フィールドラベルに従う）。

**4. ディスカバリに URL を記録：** **`unified`** ngrok トンネル（→ **9080**）で **`npm run t54:sync-ngrok-env`** または **`npm run sync:ngrok-all`** を実行 — **`MCP_SSE_PUBLIC_URL=https://<host>/mcp`** を設定し **`docs/endpoints.json`** を更新（手動で `MCP_SSE_PUBLIC_URL` を設定し `npm run docs:sync-endpoints` しても同じ）。再起動後にトンネルホスト名が変わったなら、同期を再実行して Agent.ai と Pages を揃える。

**ngrok 無料層：** 一部のリモート MCP クライアントは SSE の代わりに HTML 中間ページを受け取る；Agent.ai には有料 ngrok、Cloudflare Tunnel、またはそのページのない別の HTTPS 前が必要かもしれない。

**セキュリティ：** MCP プロセスには組み込み API キーがない；URL に届く誰でもツールを呼び出せる（ブローカー環境が許せば x402 フローもトリガー）。**トンネル + Access**、IP 許可リスト、またはテスト中のみ実行を推奨。

**ポートが既に使用中（Windows `WinError 10048`）：** 別のプロセスが同じポートにバインドされている（多くの場合前の MCP 実行の残り Python）。止める — `netstat -ano | findstr :9051` lalu `taskkill /PID <pid> /F` — または **`X402_MCP_SSE_PORT`**（と **Caddy** の `reverse_proxy` ポート）を空ポートに設定。

## 6. Streamable HTTP（直接 URL；Glama）

Smithery のホスティングプロキシは **2026-10-31** に閉じた。`*.run.tools`、`server.smithery.ai`、`@smithery/cli` を使わない。API ホストに直接接続する。

**主（Streamable HTTP）：** `https://api.agentic-swarm-marketplace.com/mcp`
**副（SSE）：** `https://api.agentic-swarm-marketplace.com/mcp/sse`（クライアントは `/mcp/messages/` に POST）

**Streamable HTTP**（SSE でなく）を期待するディレクトリは JSON-RPC（`initialize` 等）で **`POST https://<host>/mcp`** を使う。これには **`mcp` Python パッケージ ≥ 1.23** とポート **9052** の**別の**ローカルプロセスが必要：

```bash
npm run mcp:t54:streamable-http
```

統合プロキシを使う場合は `npm run mcp:t54:sse` の**隣で**実行。レジストリ用の公開 URL：**`https://<your-host>/mcp`**。

## 7. 公開「ワンラインインストール」（未来）

秘密をダウンロードせず**あなたの**公共セラー URL を向ける小さな **`npx`** または **`uvx`** スタイルのラッパーは、まだ本リポジトリで公開されていない。それまでは三者はリポジトリをクローンし、`.env` を設定し、上の JSON を使う。パッケージ化クライアントが存在すれば [llms.txt](https://www.agentic-swarm-marketplace.com/llms.txt) とこのページからリンクされる。

## 8. 関連ディスカバリファイル

| ファイル | URL |
|------|-----|
| 機械可読サイト概要 | https://www.agentic-swarm-marketplace.com/llms.txt |
| ライブセラーオリジン | https://www.agentic-swarm-marketplace.com/endpoints.json |
| Stellar x402 ディスカバリ | https://stellar.agentic-swarm-marketplace.com/.well-known/x402.json |
| Stellar 人間ページ | https://www.agentic-swarm-marketplace.com/stellar/ |
| T54 OpenAPI（生） | https://raw.githubusercontent.com/Hobie1Kenobi/agentic-crypto-swarm-prototype/master/documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml |