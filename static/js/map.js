// Map page (map.html) and the pin picker on the place form (place-form.html)
//
// The map shows where the family lived and the journeys between them, drawn on
// OpenStreetMap. On the place form, tapping the map or picking a town from
// "Find the town" moves the pin and fills in its latitude and longitude.

const TILES = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

function baseMap(element, options = {}) {
  const map = L.map(element, { scrollWheelZoom: false, worldCopyJump: true, ...options });
  L.tileLayer(TILES, {
    maxZoom: 18,
    attribution: ATTRIBUTION,
    // OpenStreetMap asks every site to say where tile requests come from
    referrerPolicy: 'strict-origin-when-cross-origin',
  }).addTo(map);
  // scroll the page, not the map, until someone taps it
  map.on('focus click', () => map.scrollWheelZoom.enable());
  map.on('blur', () => map.scrollWheelZoom.disable());
  return map;
}

// a gentle curve between two places, like the journeys drawn on an old map
function curve(from, to, steps = 32) {
  const [lat1, lng1] = from;
  let [lat2, lng2] = to;
  // cross the date line the short way
  if (lng2 - lng1 > 180) lng2 -= 360;
  if (lng1 - lng2 > 180) lng2 += 360;
  const bend = 0.2;
  const controlLat = (lat1 + lat2) / 2 + (lng2 - lng1) * bend;
  const controlLng = (lng1 + lng2) / 2 - (lat2 - lat1) * bend;
  const points = [];
  for (let i = 0; i <= steps; i += 1) {
    const t = i / steps;
    const u = 1 - t;
    points.push([
      u * u * lat1 + 2 * u * t * controlLat + t * t * lat2,
      u * u * lng1 + 2 * u * t * controlLng + t * t * lng2,
    ]);
  }
  return points;
}

// Leaflet reads a string as HTML, so names typed by the family go in as text
function textNode(text) {
  const span = document.createElement('span');
  span.textContent = text;
  return span;
}

function link(text, href) {
  const a = document.createElement('a');
  a.href = href;
  a.textContent = text;
  return a;
}

// ---------- The family map ----------

const familyMap = document.getElementById('family-map');

if (familyMap && window.L) {
  const data = JSON.parse(familyMap.dataset.map);
  const map = baseMap(familyMap);
  const bounds = [];

  data.journeys.forEach((j) => {
    const line = L.polyline(curve(j.from, j.to), {
      className: `journey journey-${j.side}`,
      weight: 3,
      dashArray: '6 6',
    }).addTo(map);
    line.bindTooltip(textNode(`${j.year}: ${j.text}`), { sticky: true });
  });

  data.pins.forEach((p) => {
    const pin = L.circleMarker([p.lat, p.lng], {
      className: `map-pin map-pin-${p.side}`,
      radius: 8,
      weight: 3,
      fillOpacity: 1,
    }).addTo(map);
    pin.bindTooltip(textNode(p.short), { permanent: true, direction: 'top', offset: [0, -8], className: 'map-label' });

    const popup = document.createElement('div');
    const name = document.createElement('strong');
    name.textContent = p.name;
    popup.append(name, document.createElement('br'));
    if (p.url) {
      popup.append(link(`${p.stories} ${p.stories === 1 ? 'story' : 'stories'}`, p.url));
    } else {
      popup.append(link('See it in the list', `#place-${p.id}`));
    }
    pin.bindPopup(popup);
    bounds.push([p.lat, p.lng]);
  });

  if (bounds.length > 1) {
    map.fitBounds(bounds, { padding: [40, 40] });
  } else if (bounds.length === 1) {
    map.setView(bounds[0], 6);
  } else {
    map.setView([30, -30], 2);
  }
}

// ---------- Picking a spot on the place form ----------

const picker = document.getElementById('pin-picker');

if (picker && window.L) {
  const latInput = document.getElementById('lat');
  const lngInput = document.getElementById('lng');
  const nameInput = document.getElementById('name');
  const status = document.getElementById('pin-status');
  const map = baseMap(picker, { scrollWheelZoom: true });
  let marker = null;

  function place(lat, lng, zoom) {
    const spot = [Number(lat), Number(lng)];
    latInput.value = spot[0].toFixed(5);
    lngInput.value = spot[1].toFixed(5);
    if (marker) {
      marker.setLatLng(spot);
    } else {
      marker = L.marker(spot, {
        draggable: true,
        icon: L.divIcon({ className: 'picker-pin', iconSize: [22, 22] }),
        keyboard: false,
      }).addTo(map);
      marker.on('dragend', () => {
        const moved = marker.getLatLng();
        place(moved.lat, moved.lng);
      });
    }
    if (zoom) map.setView(spot, zoom);
    status.textContent = 'Pinned. Drag the pin or tap the map to move it.';
  }

  if (latInput.value && lngInput.value) {
    place(latInput.value, lngInput.value, 8);
  } else {
    map.setView([30, -30], 2);
  }
  map.on('click', (event) => place(event.latlng.lat, event.latlng.lng));
  document.getElementById('clear-pin').addEventListener('click', () => {
    latInput.value = '';
    lngInput.value = '';
    if (marker) marker.remove();
    marker = null;
    status.textContent = 'No pin. It will be listed but not shown on the map.';
  });

  // typing the coordinates by hand moves the pin too
  [latInput, lngInput].forEach((input) => input.addEventListener('change', () => {
    if (latInput.value && lngInput.value && !Number.isNaN(Number(latInput.value)) && !Number.isNaN(Number(lngInput.value))) {
      place(latInput.value, lngInput.value, 8);
    }
  }));

  // "Find the town", using OpenStreetMap's place search
  const search = document.getElementById('town-search');
  const button = document.getElementById('town-find');
  const results = document.getElementById('town-results');
  let lastSearch = 0;

  async function find() {
    const query = search.value.trim() || nameInput.value.trim();
    if (!query) {
      search.focus();
      return;
    }
    // the search service asks for no more than one search a second
    const wait = 1000 - (Date.now() - lastSearch);
    if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait));
    lastSearch = Date.now();

    results.replaceChildren();
    status.textContent = 'Searching…';
    try {
      const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&q=${encodeURIComponent(query)}`;
      const response = await fetch(url, {
        referrerPolicy: 'strict-origin-when-cross-origin',
        headers: { 'Accept-Language': navigator.language || 'en' },
      });
      if (!response.ok) throw new Error(response.statusText);
      const found = await response.json();
      if (!found.length) {
        status.textContent = 'Nothing found. Try adding the state or country, or tap the map instead.';
        return;
      }
      status.textContent = 'Pick the right one:';
      found.forEach((match) => {
        const item = document.createElement('li');
        const choose = document.createElement('button');
        choose.type = 'button';
        choose.className = 'button button-outline button-small';
        choose.textContent = match.display_name;
        choose.addEventListener('click', () => {
          place(match.lat, match.lon, 9);
          if (!nameInput.value.trim()) {
            nameInput.value = match.display_name.split(',').slice(0, 2).join(',').trim();
          }
          results.replaceChildren();
        });
        item.append(choose);
        results.append(item);
      });
    } catch (error) {
      status.textContent = "The town search isn't answering. Tap the map instead.";
    }
  }

  button.addEventListener('click', find);
  search.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      find();
    }
  });
}
