import { CircleMarker, MapContainer, TileLayer } from "react-leaflet";
import useThemeTokens from "../useThemeTokens.js";

// Small map with the exam center only. A CircleMarker (drawn on canvas) instead of
// Leaflet's default image pin, which doesn't load under Vite's bundling.
export default function CenterMap({ lat, lng, label }) {
  const t = useThemeTokens(["ink", "accent"]);
  return (
    <div className="map-box" role="img" aria-label={`Map showing ${label}`}>
      <MapContainer center={[lat, lng]} zoom={14} preferCanvas scrollWheelZoom={false}
        style={{ height: "100%", width: "100%" }}>
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          maxZoom={19}
        />
        <CircleMarker center={[lat, lng]} radius={9}
          pathOptions={{ color: t.ink, weight: 2, fillColor: t.accent, fillOpacity: 0.95 }} />
      </MapContainer>
    </div>
  );
}
