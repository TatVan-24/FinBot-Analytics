import { useEffect, useState } from "react";
import "./Workspace.css";
import MarketTrends from "./MarketTrends";
import Watchlist from "./Watchlist";
import MarketNews from "./MarketNews";
import {
  getGoldMarket,
  getStockIndices,
  getCryptoMarkets,
  getHotNews,
} from "../../services/api";

// const MARKET_CATEGORIES = [
//   {
//     id: "gold",
//     name: "Gold",
//     symbol: "XAU",
//     description: "Gold market",
//   },
//   {
//     id: "stocks",
//     name: "Stock Market",
//     symbol: "STOCKS",
//     description: "Global stock indices",
//   },
//   {
//     id: "crypto",
//     name: "Cryptocurrency",
//     symbol: "CRYPTO",
//     description: "Digital asset market",
//   },
// ];

function formatPrice(value) {
  if (value == null) return "—";

  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  }).format(value);
}

function MarketCard({ market, loading, error }) {
  const change = market.changePercent;

  return (
    <article className="market-card">
      <div className="market-card-header">
        <div>
          <span className="market-symbol">{market.symbol}</span>
          <h3>{market.name}</h3>
        </div>
        <span className="market-card-indicator" />
      </div>

      <div className="market-value-placeholder">
        {loading ? "Loading..." : error ? "Unavailable" : market.value}
      </div>

      <div className="market-card-footer">
        <span>{market.description}</span>

        <span className="market-unavailable">
          {loading
            ? "Loading"
            : error
              ? "Unavailable"
              : change == null
                ? market.status || "No change data"
                : `${change >= 0 ? "+" : ""}${change.toFixed(2)}%`}
        </span>
      </div>
    </article>
  );
}


function formatNewsDate(value) {
  if (!value) return "Date unavailable";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "Date unavailable";

  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

const NEWS_CATEGORY_LABELS = {
  ai_technology: "AI & Technology",
  stock_market: "Stock Market",
  crypto: "Crypto",
  gold: "Gold",
};

function HotNewsBanner() {
  const [news, setNews] = useState([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadHotNews() {
      try {
        const response = await getHotNews(5);

        if (!active) return;

        setNews(response.items || []);
        setCurrentIndex(0);
        setError("");
      } catch (err) {
        if (!active) return;
        setError(err.message || "Unable to load hot news");
      } finally {
        if (active) setLoading(false);
      }
    }

    loadHotNews();

    return () => {
      active = false;
    };
  }, []);

  function showNext() {
    setCurrentIndex((index) => (index + 1) % news.length);
  }

  function showPrevious() {
    setCurrentIndex((index) => (index - 1 + news.length) % news.length);
  }

  if (loading) {
    return (
      <section className="hot-news-banner">
        <div className="hot-news-content">
          <span className="hot-news-label">HOT NEWS</span>
          <h2>Loading latest headlines...</h2>
        </div>
      </section>
    );
  }

  if (error || news.length === 0) {
    return (
      <section className="hot-news-banner">
        <div className="hot-news-content">
          <span className="hot-news-label">HOT NEWS</span>
          <h2>{error ? "Hot news unavailable" : "No hot news available"}</h2>
          <p>{error || "Check back later for the latest market updates."}</p>
        </div>
      </section>
    );
  }

  const currentNews = news[currentIndex];

  return (
    <section className="hot-news-banner">
      <div className="hot-news-content">
        <div className="hot-news-meta">
          <span className="hot-news-label">
            <span className="hot-news-live-dot" />
            HOT NEWS
          </span>

          <span className="hot-news-category">
            {NEWS_CATEGORY_LABELS[currentNews.category] || currentNews.category}
          </span>

          <span className="hot-news-date">
            {formatNewsDate(currentNews.published_at)}
          </span>
        </div>

        <h2>{currentNews.title}</h2>
        <p>{currentNews.summary}</p>

        <div className="hot-news-footer">
          <span className="hot-news-tag">
            {currentNews.source?.name || "News"}
          </span>

          <div className="hot-news-pagination">
            <span className="hot-news-page-count">
              {String(currentIndex + 1).padStart(2, "0")} /{" "}
              {String(news.length).padStart(2, "0")}
            </span>

            <button
              className="hot-news-arrow"
              onClick={showPrevious}
              aria-label="Previous news"
              title="Previous news"
              disabled={news.length <= 1}
            >
              ←
            </button>

            <button
              className="hot-news-arrow hot-news-next"
              onClick={showNext}
              aria-label="Next news"
              title="Next news"
              disabled={news.length <= 1}
            >
              →
            </button>
          </div>
        </div>
      </div>

      <div className="hot-news-decoration" aria-hidden="true">
        <span className="news-decoration-label">MARKET</span>
        <span className="news-decoration-symbol">↗</span>
      </div>
    </section>
  );
};

export default function Workspace() {
  const [marketData, setMarketData] = useState({
    gold: null,
    indices: null,
    crypto: null,
  });

  const [marketErrors, setMarketErrors] = useState({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;

    async function loadMarketData() {
      const results = await Promise.allSettled([
        getGoldMarket(),
        getStockIndices(),
        getCryptoMarkets(),
      ]);

      if (!active) return;

      const nextData = {
        gold: results[0].status === "fulfilled"
          ? results[0].value
          : null,
        indices: results[1].status === "fulfilled"
          ? results[1].value
          : null,
        crypto: results[2].status === "fulfilled"
          ? results[2].value
          : null,
      };

      const nextErrors = {};

      ["gold", "indices", "crypto"].forEach((key, index) => {
        if (results[index].status === "rejected") {
          nextErrors[key] = results[index].reason?.message ||
            "Unable to load market data";
        }
      });

      setMarketData(nextData);
      setMarketErrors(nextErrors);
      setLoading(false);
    }

    loadMarketData();

    return () => {
      active = false;
    };
  }, []);

  const sp500 = marketData.indices?.items?.find(
    (item) => item.symbol === "SPX"
  );

  const bitcoin = marketData.crypto?.items?.find(
    (item) => item.symbol === "BTC"
  );

  const marketCards = [
    {
      id: "gold",
      name: "Gold",
      symbol: "XAU",
      description: "USD / troy ounce",
      value: marketData.gold
        ? formatPrice(marketData.gold.market.price)
        : null,
      changePercent: marketData.gold?.market.change_percent,
      status: marketData.gold?.metadata.data_status,
    },
    {
      id: "stocks",
      name: "Stock Market",
      symbol: "SPX",
      description: "S&P 500 · Index points",
      value: sp500
        ? `${sp500.value.toLocaleString("en-US", {
            maximumFractionDigits: 2,
          })} pts`
        : null,
      changePercent: sp500?.change_percent,
      status: sp500?.metadata.data_status,
    },
    {
      id: "crypto",
      name: "Cryptocurrency",
      symbol: "BTC",
      description: "Bitcoin · USD",
      value: bitcoin ? formatPrice(bitcoin.price) : null,
      changePercent: bitcoin?.change_percent_24h,
      status: bitcoin?.data_status,
    },
  ];

  return (
    <div className="workspace-page">
      <section className="workspace-heading">
        <div>
          <div className="eyebrow">FINANCIAL OVERVIEW</div>
          <h1>Market Overview</h1>
          <p>
            Monitor financial markets and keep track of important market
            movements.
          </p>
        </div>

        <div className="workspace-date">
          <span className="date-indicator" />
          <span>
            {loading
              ? "Connecting to market data..."
              : Object.keys(marketErrors).length === 0
                ? "Market data connected"
                : "Some market data unavailable"}
          </span>
        </div>
      </section>

      <HotNewsBanner />

      <section className="market-section">
        <div className="section-heading">
          <div>
            <h2>Markets</h2>
            <p>Overview of major financial asset categories</p>
          </div>
        </div>

        <div className="market-grid">
          {marketCards.map((market) => (
            <MarketCard
              key={market.id}
              market={market}
              loading={loading}
              error={Boolean(marketErrors[market.id])}
            />
          ))}
        </div>
      </section>

      <MarketTrends />

      <div className="workspace-lower-grid">
        <Watchlist />
        <MarketNews />
      </div>
    </div>
  );
}
