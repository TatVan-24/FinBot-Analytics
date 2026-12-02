
import { useMemo, useState } from "react";
import "./MarketNews.css";

const NEWS_CATEGORIES = [
  "All",
  "AI & Technology",
  "Stock Market",
  "Crypto",
  "Gold",
];

const INITIAL_NEWS = [
  {
    id: 1,
    category: "AI & Technology",
    headline: "OpenAI introduces a new generation of AI models",
    summary:
      "Follow AI model releases, capability improvements, and their potential impact on the technology industry.",
    source: "Demo source",
    publishedAt: "Demo date",
  },
  {
    id: 2,
    category: "Stock Market",
    headline: "Technology stocks remain in focus for global investors",
    summary:
      "Explore developments in the technology sector and factors that may influence investor expectations.",
    source: "Demo source",
    publishedAt: "Demo date",
  },
  {
    id: 3,
    category: "Crypto",
    headline: "Digital asset markets attract renewed attention",
    summary:
      "Monitor developments in digital assets, market participation, and regulatory discussions.",
    source: "Demo source",
    publishedAt: "Demo date",
  },
  {
    id: 4,
    category: "Gold",
    headline: "Investors monitor gold amid global economic uncertainty",
    summary:
      "Understand the factors affecting gold demand, including central bank activity and macroeconomic conditions.",
    source: "Demo source",
    publishedAt: "Demo date",
  },
  {
    id: 5,
    category: "AI & Technology",
    headline: "AI investment continues to reshape the technology industry",
    summary:
      "Track investment trends in AI infrastructure, computing capacity, and enterprise adoption.",
    source: "Demo source",
    publishedAt: "Demo date",
  },
  {
    id: 6,
    category: "Stock Market",
    headline: "Investors pay attention to earnings and market outlook",
    summary:
      "Company earnings and forward guidance remain important inputs for equity market analysis.",
    source: "Demo source",
    publishedAt: "Demo date",
  },
];

const PAGE_SIZE = 3;

export default function MarketNews() {
  const [news] = useState(INITIAL_NEWS);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("All");
  const [currentPage, setCurrentPage] = useState(1);

  const filteredNews = useMemo(() => {
    const keyword = search.trim().toLowerCase();

    return news.filter((item) => {
      const matchesSearch =
        item.headline.toLowerCase().includes(keyword) ||
        item.summary.toLowerCase().includes(keyword);

      const matchesCategory =
        category === "All" || item.category === category;

      return matchesSearch && matchesCategory;
    });
  }, [news, search, category]);

  const totalPages = Math.max(1, Math.ceil(filteredNews.length / PAGE_SIZE));
  const safePage = Math.min(currentPage, totalPages);

  const visibleNews = filteredNews.slice(
    (safePage - 1) * PAGE_SIZE,
    safePage * PAGE_SIZE
  );

  function updateSearch(value) {
    setSearch(value);
    setCurrentPage(1);
  }

  function updateCategory(value) {
    setCategory(value);
    setCurrentPage(1);
  }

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
            <option value={item} key={item}>
              {item === "All" ? "All categories" : item}
            </option>
          ))}
        </select>
      </div>

      <div className="market-news-list">
        {visibleNews.map((item) => (
          <article className="market-news-item" key={item.id}>
            <div className="market-news-item-top">
              <span className="market-news-category">{item.category}</span>
              <span className="market-news-date">{item.publishedAt}</span>
            </div>

            <h3>{item.headline}</h3>
            <p>{item.summary}</p>

            <div className="market-news-item-footer">
              <span>{item.source}</span>
              <span className="market-news-demo-label">Demo content</span>
            </div>
          </article>
        ))}

        {visibleNews.length === 0 && (
          <div className="market-news-empty">
            <strong>No news found</strong>
            <span>Try a different keyword or category.</span>
          </div>
        )}
      </div>

      <div className="market-news-pagination">
        <span>
          {filteredNews.length === 0
            ? "No results"
            : `Showing ${(safePage - 1) * PAGE_SIZE + 1}–${Math.min(
                safePage * PAGE_SIZE,
                filteredNews.length
              )} of ${filteredNews.length} articles`}
        </span>

        <div className="market-news-page-actions">
          <button
            type="button"
            disabled={safePage <= 1}
            onClick={() => setCurrentPage((page) => page - 1)}
          >
            Previous
          </button>

          <span>
            {safePage} / {totalPages}
          </span>

          <button
            type="button"
            disabled={safePage >= totalPages}
            onClick={() => setCurrentPage((page) => page + 1)}
          >
            Next
          </button>
        </div>
      </div>
    </section>
  );
}
