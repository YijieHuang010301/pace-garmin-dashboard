function number(value, unit = "") {
  return Number.isFinite(value) ? value + unit : "—";
}

function distance(meters) {
  return Number.isFinite(meters) ? (meters / 1000).toFixed(1) + " km" : "—";
}

function duration(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  const minutes = Math.round(seconds / 60);
  return minutes >= 60 ? Math.floor(minutes / 60) + " 小时 " + minutes % 60 + " 分" : minutes + " 分钟";
}

function clock(seconds) {
  if (!Number.isFinite(seconds)) return "—";
  const rounded = Math.round(seconds);
  return Math.floor(rounded / 60) + ":" + String(rounded % 60).padStart(2, "0");
}

function range(values, format = clock) {
  if (!values || values.length === 0) return "—";
  const [first, last] = values;
  return first === last || last === undefined ? format(first) : format(first) + "–" + format(last);
}

function parseTime(value) {
  if (!/^(?:\d{1,2}:)?\d{1,3}:[0-5]\d$/.test(value)) return null;
  const parts = value.split(":").map(Number);
  if (parts.length === 3 && parts[1] > 59) return null;
  return parts.reduce((total, part) => total * 60 + part, 0);
}

module.exports = { number, distance, duration, clock, range, parseTime };
