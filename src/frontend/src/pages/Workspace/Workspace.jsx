
import { useState } from "react";
import "./Workspace.css";
import MarketTrends from "./MarketTrends";
import Watchlist from "./Watchlist";
import MarketNews from "./MarketNews";

const MARKET_CATEGORIES = [
  {
    id: "gold",
    name: "Gold",
    symbol: "XAU",
    description: "Gold market",
  },
  {
    id: "stocks",
    name: "Stock Market",
    symbol: "STOCKS",
    description: "Global stock indices",
  },
  {
    id: "crypto",
    name: "Cryptocurrency",
    symbol: "CRYPTO",
    description: "Digital asset market",
  },
];

function MarketCard({ market }) {
  return (
    <article className="market-card">
      <div className="market-card-header">
        <div>
          <span className="market-symbol">{market.symbol}</span>
          <h3>{market.name}</h3>
        </div>
        <span className="market-card-indicator" />
      </div>

      <div className="market-value-placeholder">—</div>
      <div className="market-card-footer">
        <span>{market.description}</span>
        <span className="market-unavailable">No data</span>
      </div>
    </article>
  );
}


const HOT_NEWS = [
  {
    id: 1,
    category: "ARTIFICIAL INTELLIGENCE",
    date: "Demo news",
    headline: "OpenAI introduces a new generation of AI models",
    summary:
      "Follow major AI model releases, capability improvements, and their potential impact on the technology industry.",
    tag: "AI & Technology",
  },
  {
    id: 2,
    category: "TECH INDUSTRY",
    date: "Demo news",
    headline: "OpenAI IPO speculation puts private AI companies in focus",
    summary:
      "Track developments around major private technology companies, IPO discussions, and potential market implications.",
    tag: "Business & IPO",
  },
  {
    id: 3,
    category: "GLOBAL MARKETS",
    date: "Demo news",
    headline: "Investors watch technology stocks amid changing market conditions",
    summary:
      "Explore how AI investment, earnings expectations, and macroeconomic signals may influence technology stocks.",
    tag: "Stock Market",
  },
  {
    id: 4,
    category: "FINANCIAL MARKETS",
    date: "Demo news",
    headline: "Gold remains in focus as investors monitor global uncertainty",
    summary:
      "Keep track of gold market developments, central bank activity, and factors influencing safe-haven demand.",
    tag: "Gold",
  },
];

function HotNewsBanner() {
  const [currentIndex, setCurrentIndex] = useState(0);

  const currentNews = HOT_NEWS[currentIndex];

  function showNext() {
    setCurrentIndex((index) => (index + 1) % HOT_NEWS.length);
  }

  function showPrevious() {
    setCurrentIndex(
      (index) => (index - 1 + HOT_NEWS.length) % HOT_NEWS.length
    );
  }

  return (
    <section className="hot-news-banner">
      <div className="hot-news-content">
        <div className="hot-news-meta">
          <span className="hot-news-label">
            <span className="hot-news-live-dot" />
            HOT NEWS
          </span>
          <span className="hot-news-category">{currentNews.category}</span>
          <span className="hot-news-date">{currentNews.date}</span>
        </div>

        <h2>{currentNews.headline}</h2>
        <p>{currentNews.summary}</p>

        <div className="hot-news-footer">
          <span className="hot-news-tag">{currentNews.tag}</span>

          <div className="hot-news-pagination">
            <span className="hot-news-page-count">
              {String(currentIndex + 1).padStart(2, "0")} /{" "}
              {String(HOT_NEWS.length).padStart(2, "0")}
            </span>

            <button
              className="hot-news-arrow"
              onClick={showPrevious}
              aria-label="Previous news"
              title="Previous news"
            >
              ←
            </button>

            <button
              className="hot-news-arrow hot-news-next"
              onClick={showNext}
              aria-label="Next news"
              title="Next news"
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
}


export default function Workspace() {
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
          <span>Market data not connected</span>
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
          {MARKET_CATEGORIES.map((market) => (
            <MarketCard key={market.id} market={market} />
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
