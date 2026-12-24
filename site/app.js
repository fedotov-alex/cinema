const $ = id => document.getElementById(id);
const filters = ["genre", "format", "year"];
const formatNumber = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
const shortLabels = {
  "Документальный": "Докум.",
  "Документальный сериал": "Док. сериал",
  "Мультфильм": "Мультф.",
  "Мультсериал": "Мультс.",
  "По названию": "Название",
  "Исторический": "Истор.",
  "Приключения": "Приключ.",
  "Фантастика": "Фантаст.",
};
let movies = [];
let view = "all";

function elem(tag, text, cls) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}

function icon(id) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "#" + id);
  svg.classList.add("icon");
  svg.setAttribute("aria-hidden", "true");
  svg.append(use);
  return svg;
}

function options(key) {
  const values = [...new Set(movies.map(movie => String(movie[key] ?? "")).filter(Boolean))];
  values.sort((a, b) => key === "year" ? Number(b) - Number(a) : a.localeCompare(b, "ru"));
  for (const value of values) $(key).append(new Option(value, value));
}

function cover(movie, lazy = true) {
  const container = elem("div", undefined, "cover");
  function unavailable() {
    const placeholder = elem("div", undefined, "placeholder");
    placeholder.append(icon("film"));
    placeholder.setAttribute("role", "img");
    placeholder.setAttribute("aria-label", "Постер недоступен");
    container.replaceChildren(placeholder);
  }
  if (movie.poster && /^https:\/\//i.test(movie.poster)) {
    const img = elem("img", undefined, "poster");
    img.alt = "Постер: " + movie.title;
    img.loading = lazy ? "lazy" : "eager";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("error", unavailable, { once: true });
    img.src = movie.poster;
    container.append(img);
  } else {
    unavailable();
  }
  return container;
}

function rating(movie) {
  const planned = movie.rating == null;
  const badge = elem("span", undefined, planned ? "rating unrated" : "rating");
  badge.append(icon(planned ? "bookmark" : "star"));
  if (!planned) badge.append(formatNumber.format(movie.rating));
  badge.setAttribute("aria-label", planned ? "В планах" : "Оценка " + formatNumber.format(movie.rating));
  return badge;
}

function card(movie) {
  const item = elem("article", undefined, "movie");
  const artwork = cover(movie);
  artwork.append(rating(movie));
  const body = elem("div", undefined, "body");
  const title = elem("h2", undefined, "title");
  const open = elem("button", movie.title, "open");
  open.setAttribute("aria-haspopup", "dialog");
  open.addEventListener("click", () => showDetails(movie));
  title.append(open);
  const meta = elem("p", undefined, "meta");
  for (const value of [movie.year, movie.genre].filter(Boolean)) {
    const part = elem("span", value);
    if (shortLabels[value]) part.dataset.short = shortLabels[value];
    meta.append(part);
  }
  const technical = [movie.format, movie.duration && movie.duration + " мин"].filter(Boolean);
  const credits = [technical.join(" · "), movie.director, movie.actors?.join(", ")].filter(Boolean);
  body.append(title, meta);
  for (const line of credits) body.append(elem("p", line, "credits"));
  item.append(artwork, body);
  return item;
}

function showDetails(movie) {
  const body = elem("div", undefined, "body");
  const title = elem("h2", movie.title);
  title.id = "movie-name";
  const meta = [movie.year, movie.genre, movie.format, movie.duration && movie.duration + " мин"];
  body.append(rating(movie), title, elem("p", meta.filter(Boolean).join(" · ")));
  if (movie.director) body.append(elem("p", movie.director));
  if (movie.actors?.length) body.append(elem("p", movie.actors.join(", ")));
  $("details-content").replaceChildren(cover(movie, false), body);
  $("details").showModal();
}

function render() {
  const query = $("search").value.trim().toLocaleLowerCase("ru");
  for (const key of [...filters, "sort"]) {
    const select = $(key);
    const display = select.nextElementSibling;
    display.textContent = select.selectedOptions[0].text;
    const compact = select.value ? shortLabels[display.textContent] : select.getAttribute("aria-label");
    if (compact) display.dataset.short = compact;
    else delete display.dataset.short;
    select.parentElement.classList.toggle("selected", select.selectedIndex > 0);
  }
  const filtered = movies.filter(movie => {
    if (view === "watched" && movie.rating == null || view === "watchlist" && movie.rating != null) return false;
    for (const key of filters) if ($(key).value && String(movie[key]) !== $(key).value) return false;
    return [movie.title, movie.director, ...(movie.actors || [])].join(" ").toLocaleLowerCase("ru").includes(query);
  });
  const sort = $("sort").value;
  filtered.sort((a, b) => {
    if (sort === "title") return a.title.localeCompare(b.title, "ru");
    if (sort === "year") return (Number(b.year) || 0) - (Number(a.year) || 0);
    return (b.rating ?? -1) - (a.rating ?? -1);
  });
  $("movies").replaceChildren(...filtered.map(card));
  $("movies").setAttribute("aria-busy", "false");
  $("count").textContent = "Показано: " + filtered.length;
  $("empty").hidden = filtered.length !== 0;
  window.scrollTo(0, 0);
}

function bindButtons(key, select) {
  const buttons = document.querySelectorAll("button[data-" + key + "]");
  for (const button of buttons) {
    button.addEventListener("click", () => {
      for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
      select(button.dataset[key]);
    });
  }
}

bindButtons("view", value => {
  view = value;
  render();
});
bindButtons("layout", value => {
  $("movies").className = value;
  window.scrollTo(0, 0);
});
$("close").addEventListener("click", () => $("details").close());
$("details").addEventListener("click", event => {
  if (event.target === $("details")) $("details").close();
});
$("reset").addEventListener("click", () => {
  document.querySelector(".filters").reset();
  render();
  $("search").focus();
});
document.querySelector(".filters").addEventListener("submit", event => {
  event.preventDefault();
  $("search").blur();
});
$("search").addEventListener("input", render);
document.querySelector(".filters").addEventListener("change", event => {
  if (event.target.tagName === "SELECT") render();
});

fetch("movies.json").then(response => {
  if (!response.ok) throw new Error("Не удалось загрузить кинотеку");
  return response.json();
}).then(data => {
  movies = data;
  const watched = movies.filter(movie => movie.rating != null).length;
  $("all").textContent = movies.length;
  $("watched").textContent = watched;
  $("watchlist").textContent = movies.length - watched;
  for (const key of filters) options(key);
  render();
}).catch(error => {
  $("movies").setAttribute("aria-busy", "false");
  $("error").textContent = error.message;
});
