# HKTVmall MCP Server · 香港格價及購物助手

[English](https://github.com/benjamin-di/hktvmall-mcp-server#readme) · [私隱及資料儲存](#私隱及資料儲存) · [工具一覽（英文）](https://github.com/benjamin-di/hktvmall-mcp-server#tools)

用 AI 助手一次過搜尋購物清單、比較每 100 毫升或每 100 克的價錢，亦可以找回上次買過的貨品，再加入 HKTVmall 購物車。**最後由你親自在 HKTVmall 確認訂單及付款。** 助手無法下單、付款或更改訂單。

**毋須登入即可搜尋及格價。** 執行伺服器的電腦須使用香港網絡。中英文均可搜尋，每次最多 25 樣貨品。

> 幫我格吓價，燕麥奶每 100 毫升幾錢？一次買四盒抵幾多？

<img src="docs/oat-milk.png" width="470" alt="示例中每公升一盒售 20 港元，四盒裝售 60 港元，較逐盒買慳 20 港元。">

例子中的貨品和價錢均屬虛構。四盒裝每 100 毫升售 1.50 港元，單盒裝則售 2 港元。支援 MCP Apps 的應用程式可以顯示產品卡，其他應用程式會以文字顯示資料。

## 快速開始

在使用香港網絡的電腦安裝 [uv](https://docs.astral.sh/uv/)，它會按需要下載 Python 3.12 或更新版本。按你使用的應用程式選擇以下其中一種設定。

**Claude Code** — 在專案目錄執行以下指令。

```sh
claude mcp add hktvmall -- uvx hktvmall-mcp
```

**Claude Desktop** — 到 Settings → Developer → Edit Config，儲存後重新啟動應用程式。

**Cursor** — 在 `~/.cursor/mcp.json` 設定所有專案，或在 `.cursor/mcp.json` 只設定目前的專案。

兩者均使用以下設定。如果已有 `mcpServers`，只需在當中加入 `hktvmall` 一項。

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

**試一試** — 「幫我喺 HKTVmall 搵燕麥奶，比較每 100 毫升嘅價錢，列出包裝容量同產品連結。」如果英文搜尋結果不合適，可以改用中文，例如搜尋「硬豆腐」。

**ChatGPT 及 claude.ai** 需要自行架設支援用戶端驗證方式的 [HTTPS 伺服器（英文）](https://github.com/benjamin-di/hktvmall-mcp-server#running-it-as-a-server)。以上指令只適用於可在本機啟動伺服器的應用程式。

## 登入後使用購物車及查閱訂單

在同一部電腦安裝 Google Chrome，然後執行以下指令。也可以[使用 Chromium（英文）](https://github.com/benjamin-di/hktvmall-mcp-server#signing-in)。

```sh
uvx --from "hktvmall-mcp[login]" hktvmall-mcp login
```

請親自在 HKTVmall 的網頁登入。儲存登入狀態後，視窗會自動關閉。之後可試試問助手：

- 「上次買嗰款廁紙而家幾錢？幫我搵返同一款、同一個包裝。」
- 「幫我將嗰款廁紙改做兩包，再睇吓購物車入面實際有幾多包。」
- 「仲差幾多錢先免運費？最快幾時送到？」

助手會更改真正的購物車，然後重新讀取內容，告訴你有沒有貨品因限購而減量或未能加入。送貨時段由你在結帳時選擇。

## 私隱及資料儲存

本機伺服器會儲存登入用的 Cookie、獨立的瀏覽器設定檔，亦可能快取已讀取的訂單貨品。請像保護密碼一樣保護這些檔案。伺服器運行期間，預設每六小時會更新閒置帳戶的登入狀態並讀取購物車。AI 應用程式會收到工具回傳的資料，當中可能包括購物紀錄。連接帳戶前請先查看應用程式如何處理資料。

執行 `uvx hktvmall-mcp logout` 會刪除本機的登入狀態及瀏覽器設定檔，訂單快取仍會保留。登入逾期時請重新登入。

本專案並非 HKTVmall 或香港電視網絡有限公司的官方產品，亦未獲其認可。請遵守 HKTVmall 的條款，僅使用自己的帳戶作個人購物用途。

英文文件提供[資料儲存詳情](https://github.com/benjamin-di/hktvmall-mcp-server#privacy)、[共用帳戶權限](docs/PERMISSIONS.md)及[常見問題](https://github.com/benjamin-di/hktvmall-mcp-server#troubleshooting)。
