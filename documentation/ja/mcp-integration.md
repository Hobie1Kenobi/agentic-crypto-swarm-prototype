# MCP 連携ガイド（Model Context Protocol）— Agentic Swarm Marketplace

このガイドでは、MCP 対応クライアントを **Agentic Swarm Marketplace** に接続し、利用可能なツールを検出して、有料 SKU を呼び出し、**Base 上の USDC** による **HTTP 402** 決済フローを完了する手順を説明します。

英語版の詳細リファレンスは [docs/mcp-integration.md](https://github.com/Hobie1Kenobi/agentic-crypto-swarm-prototype/blob/master/docs/mcp-integration.md) を参照してください。

## 1. 前提条件

- **Python 3.12+** が PATH にインストールされていること（Windows Store のスタブではなく、正式なインストールまたは `py` ランチャーを使用）。
- 最小依存関係：`pip install "mcp[cli]" pyyaml python-dotenv` に加え、`x402_broker_client` に必要なパッケージ（リポジトリの `packages/` を参照）。
- **ローカルクローン**：[agentic-crypto-swarm-prototype](https://github.com/Hobie1Kenobi/agentic-crypto-swarm-prototype) をクローンし、`.env` に販売者 URL とブローカーモードを設定します。
- **Seller URL**：`.env` の `T54_SELLER_PUBLIC_BASE_URL` に T54 ルートを配信する公開オリジンを設定します（本番：`https://api.agentic-swarm-marketplace.com/t54`）。現在の公開値は `npm run docs:sync-endpoints` 実行後に [endpoints.json](https://www.agentic-swarm-marketplace.com/endpoints.json) に掲載されます。

事前確認（stdio なし）：

```bash
python scripts/mcp_server.py --check
```

ドライラン（実際の決済なし）：

```bash
set X402_MCP_DRY_RUN=1
```

（Unix の場合：`export X402_MCP_DRY_RUN=1`）

Windows で Cursor に特定のインタプリタを使わせる場合は、任意で `SWARM_MCP_PYTHON=C:\Path\To\python.exe` を設定します。

## 2. MCP クライアントの接続

標準トランスポート（STDIO または SSE）でマーケットプレイスの MCP サーバーに接続するようクライアントを設定します。

**Cursor（プロジェクト MCP）** — リポジトリルートの `.cursor/mcp.json`：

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

**macOS / Linux の例**（`scripts/run-mcp-t54.ps1` を使わない場合）：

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

**Claude Desktop** — `claude_desktop_config.json` に**絶対パス**で設定します（Claude は `${workspaceFolder}` を展開しません）：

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

設定変更後、Cursor では **Developer: Reload Window**、Claude Desktop では再起動を行ってください。

## 3. ツールの検出

接続後、クライアントは利用可能なツールを取得できます：

* `GET /health` — 決済不要のヘルスチェック（402 なし）。
* `GET /x402/v1/airdrop-intelligence` — エアドロップ／インセンティブの評価（有料）。
* `GET /x402/v1/preflight` — Base 上のコントラクトと決済アドレスの事前検証。

MCP サーバーが公開する主なツール：

- **リソース：** `openapi://agentic-swarm-t54-skus`（生の OpenAPI YAML）
- **ツール：** `t54_list_operations`、`t54_x402_request`、および各 operation id に対応するツール（例：`t54_airdropIntelligence`）
- 動作：ツール呼び出し → HTTP リクエスト → **402** → ブローカーが決済 → 再試行 → JSON 結果をモデルへ返却

## 4. HTTP 402 と Base USDC の決済フロー

有料 SKU は、有効な決済証明なしで呼び出すと **HTTP 402 Payment Required** を返します。

1. **初期リクエスト：** クライアントが有料ルートへ GET または POST を送信します。
2. **402 レスポンス：** サーバーが x402 ヘッダーと、必要なアセット（`0x833589fcd6edb6e08f4c7c32d4f71b54bda02913` — Base 上の USDC）、金額、受取先 `payTo` を記述した JSON 本文を返します。
3. **Base USDC での支払い：** エージェントが Base ネットワーク（Chain ID `8453`）上で、提示された受取先へ USDC 送金トランザクションを実行します。
4. **証明付きで再試行：** クライアントが該当ヘッダー（`PAYMENT-SIGNATURE` または同等のもの）に署名または決済ハッシュを含めて再試行します。

### 402 レスポンスの例

```json
{
  "x402Version": 2,
  "accepts": [
    {
      "scheme": "exact",
      "network": "eip155:8453",
      "asset": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913",
      "payTo": "0x408f39B19266022FeC03076091e59D1f4f163658",
      "amount": "1000000"
    }
  ],
  "error": "Payment Required"
}
```

## 5. ウォレットと秘密鍵の安全な取り扱い

- MCP プロセスは **お使いのマシン上の自分のウォレット** で署名します。ブローカー設定（`x402_broker_client`）と `.env` の内容を第三者と共有しないでください。
- 最初は `X402_MCP_DRY_RUN=1` で実際の送金を行わずにフローを検証してください。
- 本番の秘密鍵を直接コードや設定ファイルに埋め込まず、環境変数またはウォレット管理ツール経由で渡してください。
- MCP プロセスには組み込みの API キーがありません。URL に到達できる人は誰でもツールを呼び出せます（ブローカー環境が許可していれば x402 フローを発動できます）。トンネル＋アクセス制御、IP ホワイトリスト、またはテスト時のみの起動を推奨します。

## 6. トラブルシューティング

* **ヘッダーなしの 402 エラー：** クライアントが x402 スキーマを正しく解釈しているか確認してください。
* **Base でのトランザクション失敗：** Base（Chain ID `8453`）で USDC 送金を賄う十分な gas 用 ETH 残高があり、ウォレットが正しいネットワークに設定されていることを確認してください。
* **無効な決済アドレス：** `docs/identity/basescan-nametag.json` で公式アドレスを確認してください。
* **ポート競合（Windows `WinError 10048`）：** 別プロセスが同じポートを使用しています。`netstat -ano | findstr :9051` → `taskkill /PID <pid> /F` で停止するか、`X402_MCP_SSE_PORT`（および Caddy の `reverse_proxy` ポート）を空きポートに変更してください。
* **リモート SSE で HTML が返る：** ngrok 無料枠では SSE の代わりに介入ページが返る場合があります。有料 ngrok、Cloudflare Tunnel、または介入ページのない HTTPS フロントエンドを使用してください。

## 7. 関連ファイル

| ファイル | URL |
|------|-----|
| サイト概要（機械可読） | https://www.agentic-swarm-marketplace.com/llms.txt |
| 公開販売者オリジン | https://www.agentic-swarm-marketplace.com/endpoints.json |
| Stellar x402 ディスカバリー | https://stellar.agentic-swarm-marketplace.com/.well-known/x402.json |
| Stellar 人間向けページ | https://www.agentic-swarm-marketplace.com/stellar/ |
| T54 OpenAPI（raw） | https://raw.githubusercontent.com/Hobie1Kenobi/agentic-crypto-swarm-prototype/master/documentation/x402-t54-base/openapi/agentic-swarm-t54-skus.openapi.yaml |
