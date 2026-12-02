
import { useState } from "react";
import "./MarketTrends.css";

const ASSETS = [
  { id: "gold", label: "Gold", symbol: "XAU" },
  { id: "stocks", label: "Stock Market", symbol: "INDEX" },
  { id: "crypto", label: "Crypto", symbol: "CRYPTO" },
];

const TIME_RANGES = ["1D", "1W", "1M", "3M", "6M", "1Y", "ALL"];

export default function MarketTrends() {
  const [selectedAsset, setSelectedAsset] = useState("gold");
  const [selectedRange, setSelectedRange] = useState("1M");

  const asset = ASSETS.find((item) => item.id === selectedAsset);

  return (
    <section className="trends-panel">
      <div className="trends-header">
        <div>
          <h2>Market Trends</h2>
          <p>Historical price movements and market performance</p>
        </div>

        <span className="trends-data-status">
          <span className="trends-status-dot" />
          Awaiting data
        </span>
      </div>

      <div className="trends-controls">
        <div className="asset-tabs" role="tablist" aria-label="Market asset">
          {ASSETS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={selectedAsset === item.id}
              className={`asset-tab ${
                selectedAsset === item.id ? "asset-tab-active" : ""
              }`}
              onClick={() => setSelectedAsset(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="range-tabs" aria-label="Chart time range">
          {TIME_RANGES.map((range) => (
            <button
              key={range}
              type="button"
              className={`range-tab ${
                selectedRange === range ? "range-tab-active" : ""
              }`}
              onClick={() => setSelectedRange(range)}
            >
              {range}
            </button>
          ))}
        </div>
      </div>

      <div className="trends-chart-area">
        <div className="chart-grid-lines" aria-hidden="true">
          <span />
          <span />
          <span />
          <span />
        </div>

        <div className="chart-empty-state">
          <div className="chart-empty-symbol">⌁</div>
          <h3>{asset.label} data is not connected</h3>
          <p>
            Historical {asset.symbol} market data for the selected period (
            {selectedRange}) will appear here when a data source is available.
          </p>
        </div>
      </div>

      <div className="trends-footer">
        <span>
          Asset: <strong>{asset.symbol}</strong>
        </span>
        <span>
          Period: <strong>{selectedRange}</strong>
        </span>
        <span>Source: Not connected</span>
      </div>
    </section>
  );
}
