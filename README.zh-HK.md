# HKTVmall MCP Server · 香港格價及購物助手

[English](https://github.com/benjamin-di/hktvmall-mcp-server#readme) · [私隱及資料儲存](#私隱及資料儲存) · [工具一覽（英文）](https://github.com/benjamin-di/hktvmall-mcp-server#tools)

用 AI 助手比較 HKTVmall 貨品的單價，找回上次買過的貨品，加入購物車。**最後由你親自在 HKTVmall 結帳及付款。** 助手無法下單、付款或更改訂單。

## 快速開始

**毋須登入即可搜尋及格價。** 請在使用香港網絡的電腦安裝 [uv](https://docs.astral.sh/uv/)。中英文均可搜尋。

**[在 Cursor 安裝](https://cursor.com/en/install-mcp?name=hktvmall&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJoa3R2bWFsbC1tY3AiXX0%3D)** · **[在 VS Code 安裝](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522hktvmall%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522hktvmall-mcp%2522%255D%257D)**

確認編輯器顯示的指令是 `uvx hktvmall-mcp` 才接受安裝。首次執行時，uv 會按需要下載 Python 3.12 或更新版本。

**Claude Code** — 在專案目錄執行以下指令。

```sh
claude mcp add hktvmall -- uvx hktvmall-mcp
```

**Codex CLI** — 在終端機執行以下指令。

```sh
codex mcp add hktvmall-local -- uvx hktvmall-mcp
```

<details>
<summary>Claude Desktop 及 Cursor、VS Code 手動設定</summary>

**VS Code** — 在命令選擇區（Command Palette）選擇 **MCP: Add Server** → **Command (stdio)**，輸入 `uvx hktvmall-mcp`，將伺服器命名為 `hktvmall`。

**Claude Desktop** — 到 Settings → Developer → Edit Config，儲存後重新啟動應用程式。

**Cursor** — 在 `~/.cursor/mcp.json` 設定所有專案，或在 `.cursor/mcp.json` 只設定目前的專案。

Claude Desktop 和 Cursor 均使用以下設定。如果已有 `mcpServers`，只需在當中加入 `hktvmall` 一項。

```json
{
  "mcpServers": {
    "hktvmall": {
      "command": "uvx",
      "args": ["hktvmall-mcp"]
    }
  }
}
```

</details>

**ChatGPT 及 claude.ai** 需要自行架設支援用戶端驗證方式的 [HTTPS 伺服器（英文）](https://github.com/benjamin-di/hktvmall-mcp-server#running-it-as-a-server)。以上本機設定使用 stdio。

### 試試搜尋

在終端機執行 `uvx hktvmall-mcp status` 可查看版本及本機登入狀態。首次使用時，`"signed_in": false` 屬正常。這個指令不會連線到 HKTVmall。要測試連線，請在 AI 助手中試問以下問題。

> 幫我喺 HKTVmall 搵燕麥奶，比較每 100 毫升嘅價錢，列出包裝容量同產品連結。一次買四盒抵幾多？

<img src="docs/oat-milk.png" width="470" alt="示例中每公升一盒售 20 港元，四盒裝售 60 港元，較逐盒買慳 20 港元。">

例子中的貨品和價錢均屬虛構。四盒裝每 100 毫升售 1.50 港元，單盒裝則售 2 港元。支援 MCP Apps 的應用程式可以顯示產品卡，其他應用程式會以文字顯示資料。

**比較每卷價錢**

> 用「廁紙」同「toilet paper」喺 HKTVmall 搜尋。喺搵到嘅貨品入面，邊款平均每卷最平？列出每包有幾多卷同產品連結。

每次最多可搜尋 25 樣貨品。如果英文搜尋結果不合適，可以改用中文，例如搜尋「硬豆腐」。

## 登入後使用購物車及查閱訂單

在同一部電腦安裝 Google Chrome，然後在終端機（Windows 請用 PowerShell）執行以下指令。也可以[使用 Chromium（英文）](https://github.com/benjamin-di/hktvmall-mcp-server#signing-in)。

```sh
uvx --from 'hktvmall-mcp[login]' hktvmall-mcp login
```

請親自在 HKTVmall 的網頁登入。儲存登入狀態後，視窗會自動關閉。
本機狀態可能仍顯示 `unverified` 及 `"signed_in": false`。登入後，可以叫助手「列出購物車入面嘅貨品，唔好改動」，確認連線是否正常。

**按購物紀錄列出補貨清單**

> 我平時買開嘅日用品，邊啲可能就快用完？同上次買同款同包裝嘅價錢比，邊啲平咗？先列清單，暫時唔好郁購物車。

**以下數量純屬示例。** 登入後，助手會更改你真正的購物車。

> **你** · 幫我搵返平時買開嘅一公升裝燕麥奶，將購物車入面嘅數量改做八盒。
>
> **助手** · 搵到你平時買開嗰款。購物車本身有兩盒，我試咗改做八盒，再查返購物車。HKTVmall 限購五盒，所以實際加咗三盒，而家**合共有五盒**。

你亦可以問「仲差幾多先免運費？」助手會按適用的送貨組別分開計算。送貨時段由你在結帳時選擇。

## 私隱及資料儲存

本機伺服器會儲存登入用的 Cookie、獨立的瀏覽器設定檔，亦可能快取已讀取的訂單貨品。請像保護密碼一樣保護這些檔案。伺服器運行期間，預設每六小時會更新閒置帳戶的登入狀態並讀取購物車。AI 應用程式會收到工具回傳的資料，當中可能包括購物紀錄。連接帳戶前請先查看應用程式如何處理資料。

執行 `uvx hktvmall-mcp logout` 會刪除本機的登入狀態及瀏覽器設定檔，訂單快取仍會保留。登入逾期時請重新登入。

本專案並非 HKTVmall 或香港電視網絡有限公司的官方產品，亦未獲其認可。請遵守 HKTVmall 的條款，僅使用自己的帳戶作個人購物用途。

英文文件提供[資料儲存詳情](https://github.com/benjamin-di/hktvmall-mcp-server#privacy)、[共用帳戶權限](docs/PERMISSIONS.md)及[常見問題](https://github.com/benjamin-di/hktvmall-mcp-server#troubleshooting)。
