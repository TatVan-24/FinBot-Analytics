
import { useEffect, useMemo, useState } from "react";
import {
  getGoldHistory,
  getStockIndexHistory,
  getCryptoHistory,
} from "../../services/api";
import "./MarketTrends.css";

const ASSETS = [
  { id: "gold", label: "Gold", symbol: "XAU" },
  { id: "stocks", label: "Stock Market", symbol: "SPX" },
  { id: "crypto", label: "Crypto", symbol: "BTC" },
];

const TIME_RANGES = ["1D", "1W", "1M", "3M", "6M", "1Y", "ALL"];

const CHART_WIDTH = 800;
const CHART_HEIGHT = 240;
const PADDING = 32;

function formatPrice(value) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(value);
}

function formatDate(value) {
  return new Date(value).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

async function fetchHistory(asset, range) {
  switch (asset.id) {
    case "gold":
      return getGoldHistory(range);
    case "stocks":
      return getStockIndexHistory("SPX", range);
    case "crypto":
      return getCryptoHistory("BTC", range);
    default:
      throw new Error("Unsupported asset");
  }
}

export default function MarketTrends() {
  const [selectedAsset, setSelectedAsset] = useState("gold");
  const [selectedRange, setSelectedRange] = useState("1M");
  const [history, setHistory] = useState([]);
  const [source, setSource] = useState("—");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const asset = ASSETS.find((item) => item.id === selectedAsset);

  useEffect(() => {
    let cancelled = false;

    async function loadHistory() {
      setLoading(true);
      setError("");
      setHistory([]);

      try {
        const response = await fetchHistory(asset, selectedRange);

        if (cancelled) return;

        const items = [...(response.items || [])].sort(
          (a, b) => new Date(a.timestamp) - new Date(b.timestamp)
        );

        setHistory(items);
        setSource(response.metadata?.source || "Unknown");
      } catch (err) {
        if (cancelled) return;
        setError(err.message || "Unable to load historical data.");
        setSource("Unavailable");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    loadHistory();

    return () => {
      cancelled = true;
    };
  }, [asset, selectedRange]);

  const chart = useMemo(() => {
    if (history.length < 2) return null;

    const prices = history.map((item) => item.price);
    const min = Math.min(...prices);
    const max = Math.max(...prices);
    const spread = max - min || 1;

    const points = history.map((item, index) => {
      const x =
        PADDING +
        (index / (history.length - 1)) * (CHART_WIDTH - PADDING * 2);

      const y =
        CHART_HEIGHT -
        PADDING -
        ((item.price - min) / spread) *
          (CHART_HEIGHT - PADDING * 2);

      return { x, y, price: item.price, timestamp: item.timestamp };
    });

    return {
      points,
      min,
      max,
      line: points.map((point) => `${point.x},${point.y}`).join(" "),
      latest: prices[prices.length - 1],
      first: prices[0],
    };
  }, [history]);

  const isPositive = chart ? chart.latest >= chart.first : true;

  return (
    <section className="trends-panel">
      <div className="trends-header">
        <div>
          <h2>Market Trends</h2>
          <p>Historical price movements and market performance</p>
        </div>

        <span className="trends-data-status">
          <span
            className="trends-status-dot"
            style={{
              background: loading
                ? "var(--warning)"
                : error
                  ? "var(--negative)"
                  : "var(--positive)",
            }}
          />
          {loading ? "Loading data" : error ? "Data unavailable" : "Data connected"}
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

        {loading ? (
          <div className="chart-empty-state">
            <h3>Loading {asset.label} history...</h3>
            <p>Fetching historical market data for {selectedRange}.</p>
          </div>
        ) : error ? (
          <div className="chart-empty-state">
            <div className="chart-empty-symbol">!</div>
            <h3>Unable to load historical data</h3>
            <p>{error}</p>
          </div>
        ) : history.length === 0 ? (
          <div className="chart-empty-state">
            <div className="chart-empty-symbol">⌁</div>
            <h3>No historical data available</h3>
            <p>No price records were returned for this period.</p>
          </div>
        ) : history.length === 1 ? (
          <div className="chart-empty-state">
            <h3>{formatPrice(history[0].price)}</h3>
            <p>Only one historical data point is available.</p>
          </div>
        ) : (
          <div className="trends-chart">
            <div className="chart-price-labels">
              <span>{formatPrice(chart.max)}</span>
              <span>{formatPrice((chart.max + chart.min) / 2)}</span>
              <span>{formatPrice(chart.min)}</span>
            </div>

            <svg
              className="trends-svg"
              viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
              preserveAspectRatio="none"
              role="img"
              aria-label={`${asset.label} historical price chart`}
            >
              <defs>
                <linearGradient id="trend-fill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.22" />
                  <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
                </linearGradient>
              </defs>

              <polygon
                points={`${chart.points[0].x},${CHART_HEIGHT - PADDING} ${chart.line} ${chart.points[chart.points.length - 1].x},${CHART_HEIGHT - PADDING}`}
                fill="url(#trend-fill)"
              />

              <polyline
                points={chart.line}
                fill="none"
                stroke={isPositive ? "var(--positive)" : "var(--negative)"}
                strokeWidth="3"
                strokeLinecap="round"
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />

              <circle
                cx={chart.points[chart.points.length - 1].x}
                cy={chart.points[chart.points.length - 1].y}
                r="5"
                fill="var(--accent)"
                stroke="var(--surface-elevated)"
                strokeWidth="2"
                vectorEffect="non-scaling-stroke"
              />
            </svg>

            <div className="chart-date-labels">
              <span>{formatDate(history[0].timestamp)}</span>
              <span>{formatDate(history[history.length - 1].timestamp)}</span>
            </div>
          </div>
        )}
      </div>

      <div className="trends-footer">
        <span>
          Asset: <strong>{asset.symbol}</strong>
        </span>
        <span>
          Period: <strong>{selectedRange}</strong>
        </span>
        <span>
          {history.length} data points
        </span>
        <span>
          Source: <strong>{source}</strong>
        </span>
      </div>
    </section>
  );
}
