import { useEffect, useState } from "react";
import "./MarketNews.css";
import { getMarketNews } from "../../services/api";

const NEWS_CATEGORIES = [
  { value: "", label: "All categories" },
  { value: "ai_technology", label: "AI & Technology" },
  { value: "stock_market", label: "Stock Market" },
  { value: "crypto", label: "Crypto" },
  { value: "gold", label: "Gold" },
];

const CATEGORY_LABELS = Object.fromEntries(
  NEWS_CATEGORIES
    .filter((item) => item.value)
    .map((item) => [item.value, item.label])
);

const PAGE_SIZE = 3;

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

export default function MarketNews() {
  const [news, setNews] = useState([]);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [currentPage, setCurrentPage] = useState(1);

  const [pagination, setPagination] = useState({
    page: 1,
    page_size: PAGE_SIZE,
    total_items: 0,
    total_pages: 0,
  });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadNews() {
      setLoading(true);
      setError("");

      try {
        const response = await getMarketNews({
          search,
          category,
          page: currentPage,
          pageSize: PAGE_SIZE,
        });

        if (!active) return;

        setNews(response.items || []);
        setPagination(response.pagination);
      } catch (err) {
        if (!active) return;

        setNews([]);
        setError(err.message || "Unable to load market news");
      } finally {
        if (active) setLoading(false);
      }
    }

    loadNews();

    return () => {
      active = false;
    };
  }, [search, category, currentPage]);

  function updateSearch(value) {
    setSearch(value);
    setCurrentPage(1);
  }

  function updateCategory(value) {
    setCategory(value);
    setCurrentPage(1);
  }

  const totalPages = Math.max(pagination.total_pages || 0, 1);

  return (
    <section className="workspace-panel market-news-panel">
      <div className="workspace-panel-header">
        <div>
          <h2>Market News</h2>
          <p>Financial and technology news highlights</p>
        </div>
      </div>

      <div className="market-news-tools">
        <input
          type="search"
          className="market-news-search"
          placeholder="Search news..."
          aria-label="Search market news"
          value={search}
          onChange={(event) => updateSearch(event.target.value)}
        />

        <select
          className="market-news-category-select"
          aria-label="Filter news category"
          value={category}
          onChange={(event) => updateCategory(event.target.value)}
        >
          {NEWS_CATEGORIES.map((item) => (
            <option value={item.value} key={item.value}>
              {item.label}
            </option>
          ))}
        </select>
      </div>

      <div className="market-news-list">
        {loading && (
          <div className="market-news-empty">
            <strong>Loading market news...</strong>
          </div>
        )}

        {!loading && error && (
          <div className="market-news-empty">
            <strong>Unable to load news</strong>
            <span>{error}</span>
          </div>
        )}

        {!loading && !error && news.map((item) => (
          <article className="market-news-item" key={item.id}>
            <div className="market-news-item-top">
              <span className="market-news-category">
                {CATEGORY_LABELS[item.category] || item.category}
              </span>

              <span className="market-news-date">
                {formatNewsDate(item.published_at)}
              </span>
            </div>

            <h3>
              <a
                href={item.article_url}
                target="_blank"
                rel="noopener noreferrer"
                className="market-news-article-link"
              >
                {item.title}
              </a>
            </h3>

            <p>{item.summary}</p>

            <div className="market-news-item-footer">
              <span>{item.source?.name || "Unknown source"}</span>
              {item.is_hot && (
                <span className="market-news-hot-label">HOT</span>
              )}
            </div>
          </article>
        ))}

        {!loading && !error && news.length === 0 && (
          <div className="market-news-empty">
            <strong>No news found</strong>
            <span>Try a different keyword or category.</span>
          </div>
        )}
      </div>

      <div className="market-news-pagination">
        <span>
          {loading
            ? "Loading..."
            : pagination.total_items === 0
              ? "No results"
              : `Showing ${
                  (pagination.page - 1) * pagination.page_size + 1
                }–${Math.min(
                  pagination.page * pagination.page_size,
                  pagination.total_items
                )} of ${pagination.total_items} articles`}
        </span>

        <div className="market-news-page-actions">
          <button
            type="button"
            disabled={loading || currentPage <= 1}
            onClick={() => setCurrentPage((page) => page - 1)}
          >
            Previous
          </button>

          <span>
            {currentPage} / {totalPages}
          </span>

          <button
            type="button"
            disabled={loading || currentPage >= totalPages}
            onClick={() => setCurrentPage((page) => page + 1)}
          >
            Next
          </button>
        </div>
      </div>
    </section>
  );
}
