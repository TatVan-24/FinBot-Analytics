import { useEffect, useMemo, useState } from "react";
import {
  getGoldMarket,
  getStockMarket,
  getCryptoMarket,
} from "../../services/api";
import "./Watchlist.css";

const INITIAL_ASSETS = [
  { id: 1, name: "Gold", symbol: "XAU", type: "Gold" },
  { id: 2, name: "Apple Inc.", symbol: "AAPL", type: "Stock" },
  { id: 3, name: "Microsoft", symbol: "MSFT", type: "Stock" },
  { id: 4, name: "Bitcoin", symbol: "BTC", type: "Crypto" },
  { id: 5, name: "Ethereum", symbol: "ETH", type: "Crypto" },
];

const FILTERS = ["All", "Gold", "Stock", "Crypto"];

function formatPrice(value, currency = "USD") {
  if (value == null || !Number.isFinite(Number(value))) return "—";

  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(Number(value));
}

function formatChange(value) {
  if (value == null || !Number.isFinite(Number(value))) return "—";

  const number = Number(value);
  return `${number > 0 ? "+" : ""}${number.toFixed(2)}%`;
}

async function fetchAssetMarket(asset) {
  let response;

  switch (asset.type) {
    case "Gold":
      response = await getGoldMarket();
      return {
        price: response.market?.price,
        change: response.market?.change_percent,
        currency: response.asset?.quote_currency || "USD",
      };

    case "Stock":
      response = await getStockMarket(asset.symbol);
      return {
        price: response.market?.price,
        change: response.market?.change_percent,
        currency: response.asset?.currency || "USD",
      };

    case "Crypto":
      response = await getCryptoMarket(asset.symbol);
      return {
        price: response.market?.price,
        change: response.market?.change_percent_24h,
        currency: response.market?.currency || "USD",
      };

    default:
      throw new Error("Unsupported asset type");
  }
}

export default function Watchlist() {
  const [assets, setAssets] = useState(INITIAL_ASSETS);
  const [marketData, setMarketData] = useState({});
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("All");
  const [showForm, setShowForm] = useState(false);
  const [newAsset, setNewAsset] = useState({
    name: "",
    symbol: "",
    type: "Stock",
  });
  const [formError, setFormError] = useState("");

  useEffect(() => {
    let cancelled = false;

    async function loadMarketData() {
      setLoading(true);

      const results = await Promise.all(
        assets.map(async (asset) => {
          try {
            const data = await fetchAssetMarket(asset);
            return [asset.id, data];
          } catch {
            return [asset.id, null];
          }
        })
      );

      if (!cancelled) {
        setMarketData(Object.fromEntries(results));
        setLoading(false);
      }
    }

    loadMarketData();

    return () => {
      cancelled = true;
    };
  }, [assets]);

  const filteredAssets = useMemo(() => {
    const keyword = search.trim().toLowerCase();

    return assets.filter((asset) => {
      const matchesSearch =
        asset.name.toLowerCase().includes(keyword) ||
        asset.symbol.toLowerCase().includes(keyword);

      const matchesFilter = filter === "All" || asset.type === filter;

      return matchesSearch && matchesFilter;
    });
  }, [assets, search, filter]);

  function addAsset(event) {
    event.preventDefault();

    const name = newAsset.name.trim();
    const symbol = newAsset.symbol.trim().toUpperCase();

    if (!name || !symbol) {
      setFormError("Please enter both asset name and symbol.");
      return;
    }

    const alreadyExists = assets.some(
      (asset) => asset.symbol.toLowerCase() === symbol.toLowerCase()
    );

    if (alreadyExists) {
      setFormError("This symbol is already in your watchlist.");
      return;
    }

    setAssets((current) => [
      ...current,
      {
        id: Date.now(),
        name,
        symbol,
        type: newAsset.type,
      },
    ]);

    setNewAsset({ name: "", symbol: "", type: "Stock" });
    setFormError("");
    setShowForm(false);
  }

  function removeAsset(id) {
    setAssets((current) => current.filter((asset) => asset.id !== id));
    setMarketData((current) => {
      const updated = { ...current };
      delete updated[id];
      return updated;
    });
  }

  return (
    <section className="workspace-panel watchlist-panel">
      <div className="workspace-panel-header watchlist-header">
        <div>
          <h2>Watchlist</h2>
          <p>Track the financial assets you care about</p>
        </div>

        <button
          type="button"
          className="watchlist-add-button"
          onClick={() => {
            setShowForm((current) => !current);
            setFormError("");
          }}
        >
          <span>+</span> Add asset
        </button>
      </div>

      {showForm && (
        <form className="watchlist-form" onSubmit={addAsset}>
          <div className="watchlist-form-fields">
            <input
              aria-label="Asset name"
              placeholder="Asset name"
              value={newAsset.name}
              onChange={(event) =>
                setNewAsset((current) => ({
                  ...current,
                  name: event.target.value,
                }))
              }
            />

            <input
              aria-label="Asset symbol"
              placeholder="Symbol (e.g. AAPL)"
              value={newAsset.symbol}
              onChange={(event) =>
                setNewAsset((current) => ({
                  ...current,
                  symbol: event.target.value,
                }))
              }
            />

            <select
              aria-label="Asset type"
              value={newAsset.type}
              onChange={(event) =>
                setNewAsset((current) => ({
                  ...current,
                  type: event.target.value,
                }))
              }
            >
              <option value="Gold">Gold</option>
              <option value="Stock">Stock</option>
              <option value="Crypto">Crypto</option>
            </select>

            <button type="submit" className="watchlist-submit">
              Add
            </button>
          </div>

          {formError && <p className="watchlist-form-error">{formError}</p>}
        </form>
      )}

      <div className="watchlist-tools">
        <input
          className="watchlist-search"
          type="search"
          placeholder="Search assets..."
          aria-label="Search watchlist"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />

        <div className="watchlist-filters" aria-label="Filter asset type">
          {FILTERS.map((item) => (
            <button
              type="button"
              key={item}
              className={`watchlist-filter ${
                filter === item ? "watchlist-filter-active" : ""
              }`}
              onClick={() => setFilter(item)}
            >
              {item}
            </button>
          ))}
        </div>
      </div>

      <div className="watchlist-table-wrap">
        <table className="watchlist-table">
          <thead>
            <tr>
              <th>Asset</th>
              <th>Type</th>
              <th>Price</th>
              <th>Change</th>
              <th aria-label="Actions" />
            </tr>
          </thead>

          <tbody>
            {filteredAssets.map((asset) => {
              const data = marketData[asset.id];

              return (
                <tr key={asset.id}>
                  <td>
                    <div className="watchlist-asset">
                      <span className="watchlist-asset-symbol">
                        {asset.symbol.slice(0, 3)}
                      </span>
                      <span>
                        <strong>{asset.name}</strong>
                        <small>{asset.symbol}</small>
                      </span>
                    </div>
                  </td>
                  <td>
                    <span className="watchlist-type">{asset.type}</span>
                  </td>
                  <td className={data ? "" : "watchlist-no-data"}>
                    {loading && !data
                      ? "Loading..."
                      : formatPrice(data?.price, data?.currency)}
                  </td>
                  <td className={data ? "" : "watchlist-no-data"}>
                    {formatChange(data?.change)}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="watchlist-remove"
                      onClick={() => removeAsset(asset.id)}
                      aria-label={`Remove ${asset.name}`}
                      title="Remove from watchlist"
                    >
                      ×
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        {filteredAssets.length === 0 && (
          <div className="watchlist-no-results">
            <strong>No assets found</strong>
            <span>Try another search or filter.</span>
          </div>
        )}
      </div>

      <div className="watchlist-footer">
        <span>{filteredAssets.length} assets displayed</span>
        <span>Market data · Backend provider</span>
      </div>
    </section>
  );
}