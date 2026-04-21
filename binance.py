"""
Binance Broker — ATHENA v8
Server-side signing. CORS-safe. Testnet + Live toggle.
"""
import hmac
import hashlib
import time
import httpx
from typing import Optional
from dataclasses import dataclass

TESTNET_BASE = "https://testnet.binance.vision"
LIVE_BASE    = "https://api.binance.com"

@dataclass
class BinanceOrder:
    symbol: str
    side: str
    qty: float
    price: float
    order_id: str
    status: str
    fee: float
    pnl: Optional[float] = None

class BinanceBroker:
    def __init__(self, api_key: str, secret: str, testnet: bool = True):
        self.api_key = api_key
        self.secret  = secret
        self.base    = TESTNET_BASE if testnet else LIVE_BASE
        self.testnet = testnet

    def _sign(self, params: dict) -> dict:
        params["timestamp"] = int(time.time() * 1000)
        query = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
        sig = hmac.new(self.secret.encode(), query.encode(), hashlib.sha256).hexdigest()
        params["signature"] = sig
        return params

    def _headers(self) -> dict:
        return {"X-MBX-APIKEY": self.api_key, "Content-Type": "application/json"}

    async def get_account(self) -> dict:
        params = self._sign({})
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(
                f"{self.base}/api/v3/account",
                params=params, headers=self._headers()
            )
            r.raise_for_status()
            return r.json()

    async def get_balance(self, asset: str = "USDT") -> float:
        account = await self.get_account()
        for b in account.get("balances", []):
            if b["asset"] == asset:
                return float(b["free"])
        return 0.0

    async def get_price(self, symbol: str) -> float:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(
                f"{self.base}/api/v3/ticker/price",
                params={"symbol": symbol}
            )
            r.raise_for_status()
            return float(r.json()["price"])

    async def place_market_order(
        self,
        symbol: str,
        side: str,
        quantity: float,
    ) -> BinanceOrder:
        params = self._sign({
            "symbol": symbol,
            "side": side,
            "type": "MARKET",
            "quantity": f"{quantity:.6f}",
        })
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.post(
                f"{self.base}/api/v3/order",
                params=params, headers=self._headers()
            )
            r.raise_for_status()
            data = r.json()

        fills = data.get("fills", [])
        avg_price = float(data.get("price", 0))
        if fills:
            total_qty = sum(float(f["qty"]) for f in fills)
            avg_price = sum(float(f["price"]) * float(f["qty"]) for f in fills) / total_qty if total_qty else 0
        fee = sum(float(f.get("commission", 0)) for f in fills)

        return BinanceOrder(
            symbol=symbol,
            side=side,
            qty=float(data.get("executedQty", quantity)),
            price=avg_price,
            order_id=str(data.get("orderId", "")),
            status=data.get("status", "UNKNOWN"),
            fee=fee,
        )

    async def get_open_orders(self, symbol: Optional[str] = None) -> list[dict]:
        params = self._sign({"symbol": symbol} if symbol else {})
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(
                f"{self.base}/api/v3/openOrders",
                params=params, headers=self._headers()
            )
            r.raise_for_status()
            return r.json()

    async def cancel_order(self, symbol: str, order_id: str) -> dict:
        params = self._sign({"symbol": symbol, "orderId": order_id})
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.delete(
                f"{self.base}/api/v3/order",
                params=params, headers=self._headers()
            )
            r.raise_for_status()
            return r.json()

    async def test_connection(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                r = await client.get(f"{self.base}/api/v3/ping")
                return r.status_code == 200
        except Exception:
            return False

# ── PUBLIC (no auth) ─────────────────────────────────
async def fetch_klines_public(
    symbol: str, interval: str, limit: int = 80,
    testnet: bool = True,
) -> list[float]:
    base = TESTNET_BASE if testnet else LIVE_BASE
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.get(
            f"{base}/api/v3/klines",
            params={"symbol": symbol, "interval": interval, "limit": limit},
        )
        r.raise_for_status()
        return [float(k[4]) for k in r.json()]  # Close prices

async def fetch_ticker_24h(symbol: str) -> dict:
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            f"{LIVE_BASE}/api/v3/ticker/24hr",
            params={"symbol": symbol},
        )
        r.raise_for_status()
        return r.json()

async def fetch_multi_asset(symbols: list[str]) -> list[dict]:
    sym_str = "[" + ",".join(f'"{s}"' for s in symbols) + "]"
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.get(
            f"{LIVE_BASE}/api/v3/ticker/24hr",
            params={"symbols": sym_str},
        )
        r.raise_for_status()
        return r.json()
