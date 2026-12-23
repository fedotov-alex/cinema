const $ = id => document.getElementById(id);
let movies = [];
let view = "all";
const formatNumber = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });
function elem(tag, text, cls) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  if (cls) element.className = cls;
  return element;
}
function options(id, key) {
  const values = [...new Set(movies.map(movie => String(movie[key] ?? "")).filter(Boolean))];
  values.sort((a, b) => key === "year" ? Number(b) - Number(a) : a.localeCompare(b, "ru"));
  for (const value of values) $(id).append(new Option(value, value));
}
function card(movie) {
  const item = elem("article", undefined, "movie");
  if (movie.poster && /^https:\/\//.test(movie.poster)) {
    const img = elem("img", undefined, "poster");
    img.src = movie.poster; img.alt = "Постер: " + movie.title; img.loading = "lazy";
    img.addEventListener("error", () => { img.removeAttribute("src"); img.alt = "Постер недоступен"; });
    item.append(img);
  } else item.append(elem("div", "", "poster"));
  item.append(elem("span", movie.rating == null ? "В планах" : formatNumber.format(movie.rating), "rating" + (movie.rating == null ? " unrated" : "")));
  const body = elem("div", undefined, "body");
  body.append(elem("h2", movie.title));
  body.append(elem("p", [movie.year, movie.genre, movie.duration ? movie.duration + " мин" : ""].filter(Boolean).join(" · "), "meta"));
  if (movie.format) body.append(elem("p", movie.format, "meta"));
  if (movie.director) body.append(elem("p", movie.director, "meta"));
  if (movie.actors?.length) body.append(elem("p", movie.actors.join(", "), "meta"));
  item.append(body);
  return item;
}
function render() {
  const query = $("search").value.trim().toLocaleLowerCase("ru");
  const filtered = movies.filter(movie => {
    if (view === "watched" && movie.rating == null || view === "watchlist" && movie.rating != null) return false;
    for (const key of ["genre", "format", "year"]) if ($(key).value && String(movie[key]) !== $(key).value) return false;
    return [movie.title, movie.director, ...movie.actors].join(" ").toLocaleLowerCase("ru").includes(query);
  });
  const sort = $("sort").value;
  filtered.sort((a, b) => sort === "title" ? a.title.localeCompare(b.title, "ru") : sort === "year" ? (Number(b.year)||0)-(Number(a.year)||0) : (b.rating ?? -1)-(a.rating ?? -1));
  $("movies").replaceChildren(...filtered.map(card));
  $("count").textContent = filtered.length ? "Показано: " + filtered.length : "Ничего не найдено";
}
document.querySelectorAll("nav button").forEach(button => button.addEventListener("click", () => {
  view = button.dataset.view;
  document.querySelectorAll("nav button").forEach(other => other.classList.toggle("active", other === button));
  render();
}));
document.querySelectorAll(".filters input, .filters select").forEach(control => control.addEventListener("input", render));
fetch("movies.json").then(response => {
  if (!response.ok) throw new Error("Не удалось загрузить кинотеку");
  return response.json();
}).then(data => {
  movies = data;
  $("stats").textContent = movies.length + " в коллекции · " + movies.filter(movie => movie.rating != null).length + " просмотрено";
  for (const key of ["genre", "format", "year"]) options(key, key);
  render();
}).catch(error => $("error").textContent = error.message);
