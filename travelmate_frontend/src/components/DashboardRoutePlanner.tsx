import { useState, useEffect, useMemo, useRef, useCallback } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { getDestinationById } from "@/lib/api";
import {
  Loader2,
  MapPin,
  Plus,
  Trash2,
  ArrowUp,
  ArrowDown,
  Navigation,
  RotateCcw,
  AlertCircle,
  AlertTriangle,
  Search,
  RefreshCcw,
  X,
  Check,
  Route as RouteIcon,
  Clock,
  Ruler,
  Compass,
} from "lucide-react";

export interface DashboardRouteStop {
  id: string;
  name: string;
  lat: number | null;
  lon: number | null;
  category?: string;
  rating?: number;
  source?: "attraction" | "manual" | "origin" | "destination";
  displayName?: string;
}

export interface DashboardRouteMetrics {
  distanceKm: number | null;
  durationMin: number | null;
  isRoadRoute: boolean;
  geometry: [number, number][] | null;
  signature?: string;
}

export interface DashboardRouteState {
  destinationKey: string;
  originQuery: string;
  origin: DashboardRouteStop | null;
  endpoint: DashboardRouteStop | null;
  stops: DashboardRouteStop[];
  metrics: DashboardRouteMetrics | null;
}

interface VerifiedAttraction {
  id?: string | number;
  name: string;
  lat?: number | null;
  lon?: number | null;
  category?: string;
  rating?: number;
}

interface GeocodeSuggestion {
  label: string;
  shortName: string;
  lat: number;
  lon: number;
}

export interface DashboardRoutePlannerProps {
  destinationKey: string;
  destinationId?: number | string | null;
  destinationName: string;
  destinationState?: string | null;
  destinationCountry?: string | null;
  destinationLat?: number | null;
  destinationLon?: number | null;
  initialAttractions?: any[];
  fallbackRoute?: { distance_km?: number; eta_hours?: number } | null;
  routeState: DashboardRouteState;
  onRouteStateChange: (
    updater: (prev: DashboardRouteState) => DashboardRouteState
  ) => void;
}

export const createEmptyRouteState = (
  destinationKey: string,
  initialOriginQuery = ""
): DashboardRouteState => ({
  destinationKey,
  originQuery: initialOriginQuery,
  origin: null,
  endpoint: null,
  stops: [],
  metrics: null,
});

export function addRouteStop(
  stops: DashboardRouteStop[],
  newStop: DashboardRouteStop
): DashboardRouteStop[] {
  const exists = stops.some(
    (s) => s.name.trim().toLowerCase() === newStop.name.trim().toLowerCase()
  );
  if (exists) return stops;
  return [...stops, newStop];
}

export function removeRouteStop(
  stops: DashboardRouteStop[],
  stopId: string
): DashboardRouteStop[] {
  return stops.filter((s) => s.id !== stopId);
}

export function moveRouteStop(
  stops: DashboardRouteStop[],
  index: number,
  direction: "up" | "down"
): DashboardRouteStop[] {
  const targetIdx = direction === "up" ? index - 1 : index + 1;
  if (index < 0 || index >= stops.length || targetIdx < 0 || targetIdx >= stops.length) {
    return stops;
  }
  const copy = [...stops];
  const temp = copy[index];
  copy[index] = copy[targetIdx];
  copy[targetIdx] = temp;
  return copy;
}

export function haversineKm(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number
): number {
  const R = 6371;
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return R * c;
}

function isValidCoord(lat: unknown, lon: unknown): boolean {
  if (lat === null || lat === undefined || lon === null || lon === undefined) {
    return false;
  }
  const latNum = Number(lat);
  const lonNum = Number(lon);
  return (
    Number.isFinite(latNum) &&
    Number.isFinite(lonNum) &&
    latNum >= -90 &&
    latNum <= 90 &&
    lonNum >= -180 &&
    lonNum <= 180 &&
    !(latNum === 0 && lonNum === 0)
  );
}

function formatDuration(minutes: number | null): string {
  if (minutes === null || !Number.isFinite(minutes) || minutes < 0) return "—";
  const rounded = Math.round(minutes);
  if (rounded < 60) return `${rounded} min`;
  const hrs = Math.floor(rounded / 60);
  const mins = rounded % 60;
  return mins > 0 ? `${hrs}h ${mins}m` : `${hrs}h`;
}

async function searchPlacesFree(
  query: string,
  signal?: AbortSignal
): Promise<GeocodeSuggestion[]> {
  const trimmed = query.trim();
  if (trimmed.length < 2) return [];

  // Primary: OpenStreetMap Nominatim (free, no API key)
  try {
    const nomUrl = `https://nominatim.openstreetmap.org/search?format=json&limit=5&addressdetails=1&q=${encodeURIComponent(
      trimmed
    )}`;
    const res = await fetch(nomUrl, {
      signal,
      headers: { Accept: "application/json" },
    });
    if (res.ok) {
      const data = await res.json();
      if (Array.isArray(data) && data.length > 0) {
        const mapped = data
          .filter((item: any) => isValidCoord(item.lat, item.lon))
          .map((item: any) => {
            const label = String(item.display_name || item.name || trimmed);
            const shortName =
              item.name || label.split(",")[0]?.trim() || trimmed;
            return {
              label,
              shortName,
              lat: Number(item.lat),
              lon: Number(item.lon),
            };
          });
        if (mapped.length > 0) return mapped;
      }
    }
  } catch (err: any) {
    if (err?.name === "AbortError") throw err;
  }

  // Fallback: Open-Meteo Geocoding API (free, no API key)
  try {
    const omUrl = `https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(
      trimmed
    )}&count=5&language=en&format=json`;
    const res = await fetch(omUrl, { signal });
    if (res.ok) {
      const data = await res.json();
      const results = data?.results || [];
      if (Array.isArray(results)) {
        return results
          .filter((item: any) => isValidCoord(item.latitude, item.longitude))
          .map((item: any) => {
            const parts = [item.name, item.admin1, item.country].filter(Boolean);
            return {
              label: parts.join(", "),
              shortName: String(item.name || trimmed),
              lat: Number(item.latitude),
              lon: Number(item.longitude),
            };
          });
      }
    }
  } catch (err: any) {
    if (err?.name === "AbortError") throw err;
  }

  return [];
}

function makeMarkerIcon(label: string, bgColor: string) {
  return L.divIcon({
    className: "dashboard-route-marker",
    html: `
      <div style="
        position: relative;
        display: flex;
        flex-direction: column;
        align-items: center;
        transform: translate(-50%, -100%);
      ">
        <div style="
          background-color: ${bgColor};
          color: #ffffff;
          border: 2px solid #ffffff;
          border-radius: 9999px;
          min-width: 26px;
          height: 26px;
          padding: 0 5px;
          display: flex;
          align-items: center;
          justify-content: center;
          font-weight: 700;
          font-size: 11px;
          box-shadow: 0 3px 8px rgba(0,0,0,0.28);
        ">${label}</div>
        <div style="
          width: 0;
          height: 0;
          border-left: 5px solid transparent;
          border-right: 5px solid transparent;
          border-top: 6px solid ${bgColor};
          margin-top: -1px;
        "></div>
      </div>
    `,
    iconSize: [26, 32],
    iconAnchor: [13, 32],
    popupAnchor: [0, -32],
  });
}

function buildPopupElement(
  roleLabel: string,
  badgeColor: string,
  stop: DashboardRouteStop
): HTMLElement {
  const container = document.createElement("div");
  container.style.cssText = "font-family: sans-serif; font-size: 12px; color: #0f172a; min-width: 140px;";

  const header = document.createElement("div");
  header.style.cssText = "display: flex; align-items: center; gap: 6px; margin-bottom: 4px;";

  const badge = document.createElement("span");
  badge.textContent = roleLabel;
  badge.style.cssText = `background: ${badgeColor}; color: #fff; font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 4px;`;
  header.appendChild(badge);

  if (stop.category || stop.rating) {
    const meta = document.createElement("span");
    meta.style.cssText = "color: #64748b; font-size: 10px;";
    meta.textContent = [stop.category, stop.rating ? `${stop.rating}★` : null]
      .filter(Boolean)
      .join(" · ");
    header.appendChild(meta);
  }
  container.appendChild(header);

  const title = document.createElement("div");
  title.style.cssText = "font-size: 13px; font-weight: 700; margin-bottom: 2px;";
  title.textContent = stop.name;
  container.appendChild(title);

  if (stop.lat !== null && stop.lon !== null) {
    const coords = document.createElement("div");
    coords.style.cssText = "font-family: monospace; font-size: 10px; color: #64748b;";
    coords.textContent = `${stop.lat.toFixed(4)}°, ${stop.lon.toFixed(4)}°`;
    container.appendChild(coords);
  }

  return container;
}

export const DashboardRoutePlanner = ({
  destinationKey,
  destinationId,
  destinationName,
  destinationState,
  destinationCountry,
  destinationLat,
  destinationLon,
  initialAttractions = [],
  fallbackRoute,
  routeState,
  onRouteStateChange,
}: DashboardRoutePlannerProps) => {
  // Verified attractions & endpoint loading state
  const [attractions, setAttractions] = useState<VerifiedAttraction[]>([]);
  const [attractionsLoading, setAttractionsLoading] = useState(false);
  const [attractionsError, setAttractionsError] = useState<string | null>(null);
  const [attractionFilter, setAttractionFilter] = useState("");
  const [endpointLoading, setEndpointLoading] = useState(false);
  const [endpointError, setEndpointError] = useState<string | null>(null);

  // Origin suggestions state
  const [originSuggestions, setOriginSuggestions] = useState<GeocodeSuggestion[]>([]);
  const [originSearching, setOriginSearching] = useState(false);
  const [originDropdownOpen, setOriginDropdownOpen] = useState(false);
  const [originError, setOriginError] = useState<string | null>(null);
  const originAutoGeocodedRef = useRef<string>("");

  // Manual stop input + suggestions state
  const [manualStopQuery, setManualStopQuery] = useState("");
  const [stopSuggestions, setStopSuggestions] = useState<GeocodeSuggestion[]>([]);
  const [stopSearching, setStopSearching] = useState(false);
  const [stopDropdownOpen, setStopDropdownOpen] = useState(false);
  const [stopError, setStopError] = useState<string | null>(null);

  // Route calculation state
  const [routeLoading, setRouteLoading] = useState(false);
  const [routeError, setRouteError] = useState<string | null>(null);
  const [routeRetryNonce, setRouteRetryNonce] = useState(0);

  // Leaflet refs
  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const polylineRef = useRef<L.Polyline | null>(null);
  const casingRef = useRef<L.Polyline | null>(null);

  // Refs for latest callback safety
  const originWrapperRef = useRef<HTMLDivElement>(null);
  const stopWrapperRef = useRef<HTMLDivElement>(null);

  // Close suggestion dropdowns on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (originWrapperRef.current && !originWrapperRef.current.contains(e.target as Node)) {
        setOriginDropdownOpen(false);
      }
      if (stopWrapperRef.current && !stopWrapperRef.current.contains(e.target as Node)) {
        setStopDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  // Load verified destination coordinates + attractions whenever destination changes
  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();

    const mergeAttractions = (lists: any[][]): VerifiedAttraction[] => {
      const seen = new Set<string>();
      const merged: VerifiedAttraction[] = [];
      for (const list of lists) {
        if (!Array.isArray(list)) continue;
        for (const item of list) {
          const name = String(item?.name || "").trim();
          if (!name) continue;
          const norm = name.toLowerCase();
          if (seen.has(norm)) continue;
          seen.add(norm);
          merged.push({
            id: item.id,
            name,
            lat: isValidCoord(item.lat, item.lon) ? Number(item.lat) : null,
            lon: isValidCoord(item.lat, item.lon) ? Number(item.lon) : null,
            category: item.category || undefined,
            rating: typeof item.rating === "number" ? item.rating : undefined,
          });
        }
      }
      return merged;
    };

    const loadDestinationData = async () => {
      setAttractionFilter("");
      setAttractionsError(null);
      setEndpointError(null);

      let resolvedLat = isValidCoord(destinationLat, destinationLon)
        ? Number(destinationLat)
        : null;
      let resolvedLon = isValidCoord(destinationLat, destinationLon)
        ? Number(destinationLon)
        : null;
      let fetchedAttractions: any[] = [];

      if (destinationId !== null && destinationId !== undefined && destinationId !== "") {
        setAttractionsLoading(true);
        setEndpointLoading(resolvedLat === null || resolvedLon === null);
        try {
          const detail = await getDestinationById(destinationId);
          if (cancelled) return;
          if (Array.isArray(detail?.attractions)) {
            fetchedAttractions = detail.attractions;
          }
          if (resolvedLat === null && isValidCoord(detail?.lat, detail?.lon)) {
            resolvedLat = Number(detail.lat);
            resolvedLon = Number(detail.lon);
          }
        } catch {
          if (cancelled) return;
          setAttractionsError("Could not load verified attractions right now.");
        } finally {
          if (!cancelled) setAttractionsLoading(false);
        }
      }

      if (cancelled) return;
      setAttractions(mergeAttractions([fetchedAttractions, initialAttractions]));

      // Fallback geocoding for destination endpoint if coordinates are still absent
      if (resolvedLat === null || resolvedLon === null) {
        if (!destinationName || destinationName === "Destination") {
          setEndpointLoading(false);
          setEndpointError("Destination coordinates are unavailable.");
          return;
        }
        setEndpointLoading(true);
        try {
          const geoQuery = [destinationName, destinationState, destinationCountry]
            .filter(Boolean)
            .join(", ");
          const results = await searchPlacesFree(geoQuery, controller.signal);
          if (cancelled) return;
          if (results.length > 0) {
            resolvedLat = results[0].lat;
            resolvedLon = results[0].lon;
          } else {
            setEndpointError(
              `Could not resolve map coordinates for ${destinationName}.`
            );
          }
        } catch (err: any) {
          if (err?.name === "AbortError" || cancelled) return;
          setEndpointError(
            `Location lookup failed for ${destinationName}.`
          );
        } finally {
          if (!cancelled) setEndpointLoading(false);
        }
      } else {
        setEndpointLoading(false);
      }

      if (cancelled) return;
      const endpointObj: DashboardRouteStop = {
        id: `endpoint:${destinationKey}`,
        name: destinationName,
        lat: resolvedLat,
        lon: resolvedLon,
        source: "destination",
        displayName: [destinationName, destinationState, destinationCountry]
          .filter(Boolean)
          .join(", "),
      };
      onRouteStateChange((prev) =>
        prev.destinationKey === destinationKey
          ? { ...prev, endpoint: endpointObj }
          : prev
      );
    };

    loadDestinationData();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [
    destinationKey,
    destinationId,
    destinationName,
    destinationState,
    destinationCountry,
    destinationLat,
    destinationLon,
  ]);

  // If trip_overview provided an initial origin query and origin isn't resolved yet, geocode once per destination
  useEffect(() => {
    const query = routeState.originQuery.trim();
    if (
      !query ||
      routeState.origin !== null ||
      originAutoGeocodedRef.current === `${destinationKey}|${query}`
    ) {
      return;
    }
    originAutoGeocodedRef.current = `${destinationKey}|${query}`;
    let cancelled = false;
    const controller = new AbortController();

    setOriginSearching(true);
    setOriginError(null);
    searchPlacesFree(query, controller.signal)
      .then((results) => {
        if (cancelled) return;
        if (results.length > 0) {
          const top = results[0];
          onRouteStateChange((prev) =>
            prev.destinationKey === destinationKey && prev.origin === null
              ? {
                  ...prev,
                  origin: {
                    id: `origin:${top.lat}:${top.lon}`,
                    name: top.shortName,
                    displayName: top.label,
                    lat: top.lat,
                    lon: top.lon,
                    source: "origin",
                  },
                }
              : prev
          );
        }
      })
      .catch((err: any) => {
        if (err?.name !== "AbortError" && !cancelled) {
          setOriginError("Could not auto-locate starting city. Please pick from suggestions.");
        }
      })
      .finally(() => {
        if (!cancelled) setOriginSearching(false);
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [destinationKey, routeState.origin, routeState.originQuery, onRouteStateChange]);

  // Debounced origin autocomplete suggestions
  useEffect(() => {
    const query = routeState.originQuery.trim();
    if (!originDropdownOpen || query.length < 2) {
      setOriginSuggestions([]);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setOriginSearching(true);
      setOriginError(null);
      try {
        const results = await searchPlacesFree(query, controller.signal);
        setOriginSuggestions(results);
      } catch (err: any) {
        if (err?.name !== "AbortError") {
          setOriginError("Location suggestion service temporarily unavailable.");
          setOriginSuggestions([]);
        }
      } finally {
        setOriginSearching(false);
      }
    }, 350);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [routeState.originQuery, originDropdownOpen]);

  // Debounced manual stop autocomplete suggestions
  useEffect(() => {
    const query = manualStopQuery.trim();
    if (!stopDropdownOpen || query.length < 2) {
      setStopSuggestions([]);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setStopSearching(true);
      setStopError(null);
      try {
        const scoped = destinationName
          ? `${query}, ${destinationName}`
          : query;
        let results = await searchPlacesFree(scoped, controller.signal);
        if (results.length === 0) {
          results = await searchPlacesFree(query, controller.signal);
        }
        setStopSuggestions(results);
      } catch (err: any) {
        if (err?.name !== "AbortError") {
          setStopSuggestions([]);
        }
      } finally {
        setStopSearching(false);
      }
    }, 350);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [manualStopQuery, stopDropdownOpen, destinationName]);

  // Ordered full route sequence: [origin?, ...intermediateStops, endpoint?]
  const orderedRoutePoints = useMemo(() => {
    const pts: DashboardRouteStop[] = [];
    if (routeState.origin) pts.push(routeState.origin);
    pts.push(...routeState.stops);
    if (routeState.endpoint) pts.push(routeState.endpoint);
    return pts;
  }, [routeState.origin, routeState.stops, routeState.endpoint]);

  const mappedRoutePoints = useMemo(
    () => orderedRoutePoints.filter((p) => isValidCoord(p.lat, p.lon)),
    [orderedRoutePoints]
  );

  const unmappedStops = useMemo(
    () => routeState.stops.filter((p) => !isValidCoord(p.lat, p.lon)),
    [routeState.stops]
  );

  const routeCoordSignature = useMemo(
    () =>
      mappedRoutePoints
        .map((p) => `${Number(p.lat).toFixed(5)},${Number(p.lon).toFixed(5)}`)
        .join("|"),
    [mappedRoutePoints]
  );

  // Recalculate route via OSRM whenever origin, stops order/membership, or endpoint changes
  useEffect(() => {
    if (mappedRoutePoints.length < 2) {
      setRouteLoading(false);
      setRouteError(null);
      onRouteStateChange((prev) =>
        prev.destinationKey === destinationKey && prev.metrics !== null
          ? { ...prev, metrics: null }
          : prev
      );
      return;
    }

    // Preserve already-calculated route when returning to the Route tab if sequence hasn't changed
    if (
      routeRetryNonce === 0 &&
      routeState.metrics &&
      routeState.metrics.signature === routeCoordSignature
    ) {
      setRouteLoading(false);
      if (!routeState.metrics.isRoadRoute) {
        setRouteError(
          "Live road routing is currently unavailable — showing straight-line distance estimate."
        );
      } else {
        setRouteError(null);
      }
      return;
    }

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 7000);
    let cancelled = false;

    const coords = mappedRoutePoints.map((p) => [Number(p.lat), Number(p.lon)] as [number, number]);
    const locStr = coords.map(([lat, lon]) => `${lon},${lat}`).join(";");
    const url = `https://router.project-osrm.org/route/v1/driving/${locStr}?overview=full&geometries=geojson`;

    const computeHaversineFallback = (): DashboardRouteMetrics => {
      let totalKm = 0;
      for (let i = 0; i < coords.length - 1; i++) {
        totalKm += haversineKm(coords[i][0], coords[i][1], coords[i + 1][0], coords[i + 1][1]);
      }
      const roundedKm = Math.round(totalKm * 10) / 10;
      const estMin = Math.round((roundedKm / 50) * 60);
      return {
        distanceKm: roundedKm,
        durationMin: estMin,
        isRoadRoute: false,
        geometry: null,
        signature: routeCoordSignature,
      };
    };

    const run = async () => {
      setRouteLoading(true);
      setRouteError(null);
      try {
        const res = await fetch(url, { signal: controller.signal });
        if (!res.ok) throw new Error(`Routing service HTTP ${res.status}`);
        const data = await res.json();
        if (cancelled) return;

        if (data?.code === "Ok" && Array.isArray(data.routes) && data.routes.length > 0) {
          const r = data.routes[0];
          const rawCoords = r.geometry?.coordinates || [];
          const geometry: [number, number][] = rawCoords
            .filter((pt: any) => Array.isArray(pt) && pt.length >= 2)
            .map((pt: [number, number]) => [pt[1], pt[0]]);
          const metrics: DashboardRouteMetrics = {
            distanceKm: Math.round((Number(r.distance || 0) / 1000) * 10) / 10,
            durationMin: Math.round(Number(r.duration || 0) / 60),
            isRoadRoute: true,
            geometry: geometry.length > 1 ? geometry : null,
            signature: routeCoordSignature,
          };
          onRouteStateChange((prev) =>
            prev.destinationKey === destinationKey ? { ...prev, metrics } : prev
          );
        } else {
          throw new Error("No driving route returned");
        }
      } catch {
        if (cancelled) return;
        const fallback = computeHaversineFallback();
        setRouteError(
          "Live road routing is currently unavailable — showing straight-line distance estimate."
        );
        onRouteStateChange((prev) =>
          prev.destinationKey === destinationKey ? { ...prev, metrics: fallback } : prev
        );
      } finally {
        clearTimeout(timeoutId);
        if (!cancelled) setRouteLoading(false);
      }
    };

    run();
    return () => {
      cancelled = true;
      clearTimeout(timeoutId);
      controller.abort();
    };
  }, [routeCoordSignature, destinationKey, routeRetryNonce]);

  // Initialize Leaflet map once and keep responsive across tab switches via ResizeObserver
  useEffect(() => {
    const container = mapContainerRef.current;
    if (!container) return;

    if (!mapRef.current) {
      const center: [number, number] = isValidCoord(destinationLat, destinationLon)
        ? [Number(destinationLat), Number(destinationLon)]
        : [20.5937, 78.9629];

      const map = L.map(container, {
        center,
        zoom: isValidCoord(destinationLat, destinationLon) ? 11 : 5,
        zoomControl: true,
        scrollWheelZoom: true,
      });

      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).addTo(map);

      markersLayerRef.current = L.layerGroup().addTo(map);
      mapRef.current = map;

      setTimeout(() => {
        map.invalidateSize();
      }, 100);
    }

    const observer =
      typeof ResizeObserver !== "undefined"
        ? new ResizeObserver(() => {
            if (mapRef.current) {
              mapRef.current.invalidateSize();
            }
          })
        : null;
    observer?.observe(container);

    return () => {
      observer?.disconnect();
      if (mapRef.current) {
        mapRef.current.remove();
        mapRef.current = null;
        markersLayerRef.current = null;
        polylineRef.current = null;
        casingRef.current = null;
      }
    };
  }, []);

  // Sync markers and polyline whenever route points or geometry change
  useEffect(() => {
    const map = mapRef.current;
    const markersLayer = markersLayerRef.current;
    if (!map || !markersLayer) return;

    markersLayer.clearLayers();
    if (polylineRef.current) {
      polylineRef.current.remove();
      polylineRef.current = null;
    }
    if (casingRef.current) {
      casingRef.current.remove();
      casingRef.current = null;
    }

    if (mappedRoutePoints.length === 0) return;

    const bounds = L.latLngBounds([]);
    let stopCounter = 0;

    mappedRoutePoints.forEach((pt) => {
      const lat = Number(pt.lat);
      const lon = Number(pt.lon);
      bounds.extend([lat, lon]);

      const isOrigin = pt.source === "origin";
      const isEndpoint = pt.source === "destination";
      let badgeColor = "#0284c7";
      let markerLabel = "";
      let roleLabel = "";

      if (isOrigin) {
        badgeColor = "#10b981";
        markerLabel = "S";
        roleLabel = "Start";
      } else if (isEndpoint) {
        badgeColor = "#f43f5e";
        markerLabel = "D";
        roleLabel = "Destination";
      } else {
        stopCounter += 1;
        markerLabel = String(stopCounter);
        roleLabel = `Stop #${stopCounter}`;
      }

      const marker = L.marker([lat, lon], {
        icon: makeMarkerIcon(markerLabel, badgeColor),
      });
      marker.bindPopup(buildPopupElement(roleLabel, badgeColor, pt));
      markersLayer.addLayer(marker);
    });

    const geom = routeState.metrics?.geometry;
    if (geom && geom.length > 1) {
      casingRef.current = L.polyline(geom, {
        color: "#ffffff",
        weight: 6,
        opacity: 0.85,
        lineCap: "round",
        lineJoin: "round",
      }).addTo(map);
      polylineRef.current = L.polyline(geom, {
        color: "#2563eb",
        weight: 4,
        opacity: 0.95,
        lineCap: "round",
        lineJoin: "round",
      }).addTo(map);
      geom.forEach(([lat, lon]) => bounds.extend([lat, lon]));
    } else if (mappedRoutePoints.length > 1) {
      const direct: [number, number][] = mappedRoutePoints.map((p) => [
        Number(p.lat),
        Number(p.lon),
      ]);
      polylineRef.current = L.polyline(direct, {
        color: "#64748b",
        weight: 3,
        dashArray: "6, 8",
        opacity: 0.8,
      }).addTo(map);
    }

    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 14 });
    }
  }, [mappedRoutePoints, routeState.metrics?.geometry]);

  const handleFitBounds = useCallback(() => {
    const map = mapRef.current;
    if (!map || mappedRoutePoints.length === 0) return;
    const bounds = L.latLngBounds([]);
    const geom = routeState.metrics?.geometry;
    if (geom && geom.length > 1) {
      geom.forEach(([lat, lon]) => bounds.extend([lat, lon]));
    } else {
      mappedRoutePoints.forEach((p) => bounds.extend([Number(p.lat), Number(p.lon)]));
    }
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 14 });
    }
  }, [mappedRoutePoints, routeState.metrics?.geometry]);

  // Handlers
  const handleSelectOriginSuggestion = (s: GeocodeSuggestion) => {
    setOriginDropdownOpen(false);
    setOriginError(null);
    onRouteStateChange((prev) => ({
      ...prev,
      originQuery: s.shortName,
      origin: {
        id: `origin:${s.lat}:${s.lon}`,
        name: s.shortName,
        displayName: s.label,
        lat: s.lat,
        lon: s.lon,
        source: "origin",
      },
    }));
  };

  const handleGeocodeOriginSubmit = async () => {
    const query = routeState.originQuery.trim();
    if (!query) return;
    setOriginSearching(true);
    setOriginError(null);
    setOriginDropdownOpen(false);
    try {
      const results = await searchPlacesFree(query);
      if (results.length > 0) {
        handleSelectOriginSuggestion(results[0]);
      } else {
        setOriginError(`No location found for "${query}". Try a city or landmark name.`);
      }
    } catch {
      setOriginError("Failed to look up starting location. Please retry.");
    } finally {
      setOriginSearching(false);
    }
  };

  const handleClearOrigin = () => {
    setOriginError(null);
    setOriginSuggestions([]);
    setOriginDropdownOpen(false);
    onRouteStateChange((prev) => ({
      ...prev,
      originQuery: "",
      origin: null,
    }));
  };

  const handleAddAttraction = (att: VerifiedAttraction) => {
    const newStop: DashboardRouteStop = {
      id: `att:${att.id ?? att.name.toLowerCase()}`,
      name: att.name,
      lat: isValidCoord(att.lat, att.lon) ? Number(att.lat) : null,
      lon: isValidCoord(att.lat, att.lon) ? Number(att.lon) : null,
      category: att.category,
      rating: att.rating,
      source: "attraction",
    };
    onRouteStateChange((prev) => ({
      ...prev,
      stops: addRouteStop(prev.stops, newStop),
    }));
  };

  const handleSelectStopSuggestion = (s: GeocodeSuggestion) => {
    setStopDropdownOpen(false);
    setStopError(null);
    setManualStopQuery("");
    const newStop: DashboardRouteStop = {
      id: `manual:${Date.now()}:${s.shortName.toLowerCase()}`,
      name: s.shortName,
      displayName: s.label,
      lat: s.lat,
      lon: s.lon,
      source: "manual",
    };
    onRouteStateChange((prev) => ({
      ...prev,
      stops: addRouteStop(prev.stops, newStop),
    }));
  };

  const handleAddManualStop = async () => {
    const query = manualStopQuery.trim();
    if (!query) return;
    setStopSearching(true);
    setStopError(null);
    setStopDropdownOpen(false);
    try {
      const scoped = destinationName ? `${query}, ${destinationName}` : query;
      let results = await searchPlacesFree(scoped);
      if (results.length === 0) {
        results = await searchPlacesFree(query);
      }
      if (results.length > 0) {
        handleSelectStopSuggestion(results[0]);
      } else {
        // Add as unmapped stop without fabricating coordinates
        const unmapped: DashboardRouteStop = {
          id: `manual:${Date.now()}:${query.toLowerCase()}`,
          name: query,
          lat: null,
          lon: null,
          source: "manual",
        };
        onRouteStateChange((prev) => ({
          ...prev,
          stops: addRouteStop(prev.stops, unmapped),
        }));
        setManualStopQuery("");
        setStopError(
          `Added "${query}" to your stop list, but coordinates were not found for map plotting.`
        );
      }
    } catch {
      const unmapped: DashboardRouteStop = {
        id: `manual:${Date.now()}:${query.toLowerCase()}`,
        name: query,
        lat: null,
        lon: null,
        source: "manual",
      };
      onRouteStateChange((prev) => ({
        ...prev,
        stops: addRouteStop(prev.stops, unmapped),
      }));
      setManualStopQuery("");
      setStopError("Geocoding service unavailable — stop added without map coordinates.");
    } finally {
      setStopSearching(false);
    }
  };

  const handleRemoveStop = (stopId: string) => {
    onRouteStateChange((prev) => ({
      ...prev,
      stops: removeRouteStop(prev.stops, stopId),
    }));
  };

  const handleMoveStop = (idx: number, direction: "up" | "down") => {
    onRouteStateChange((prev) => ({
      ...prev,
      stops: moveRouteStop(prev.stops, idx, direction),
    }));
  };

  const filteredAttractions = useMemo(() => {
    const q = attractionFilter.trim().toLowerCase();
    if (!q) return attractions;
    return attractions.filter(
      (a) =>
        a.name.toLowerCase().includes(q) ||
        (a.category || "").toLowerCase().includes(q)
    );
  }, [attractions, attractionFilter]);

  const metrics = routeState.metrics;

  return (
    <div className="space-y-4">
      {/* Compact Header & Metrics Strip */}
      <div className="flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-2">
          <Compass className="h-4 w-4 text-primary" />
          <span className="text-sm font-semibold">Interactive Route Planner</span>
          <Badge variant="outline" className="text-[11px] font-normal">
            {orderedRoutePoints.length} point{orderedRoutePoints.length === 1 ? "" : "s"}
          </Badge>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {routeLoading && (
            <Badge variant="secondary" className="text-[11px] gap-1">
              <Loader2 className="h-3 w-3 animate-spin" /> Calculating...
            </Badge>
          )}
          {metrics?.distanceKm !== null && metrics?.distanceKm !== undefined && (
            <Badge
              variant="outline"
              className={`text-xs gap-1 font-semibold ${
                metrics.isRoadRoute
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300"
              }`}
            >
              <Ruler className="h-3 w-3" />
              {metrics.distanceKm} km
              {!metrics.isRoadRoute && " (est.)"}
            </Badge>
          )}
          {metrics?.durationMin !== null && metrics?.durationMin !== undefined && (
            <Badge variant="outline" className="text-xs gap-1 font-medium">
              <Clock className="h-3 w-3 text-primary" />
              ~{formatDuration(metrics.durationMin)}
            </Badge>
          )}
          {routeError && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs"
              onClick={() => setRouteRetryNonce((n) => n + 1)}
            >
              <RefreshCcw className="h-3 w-3 mr-1" /> Retry
            </Button>
          )}
        </div>
      </div>

      {/* Compact Leaflet / OpenStreetMap Map */}
      <div className="relative rounded-xl overflow-hidden border border-border/70 bg-muted/20">
        <div className="absolute top-2.5 right-2.5 z-[400]">
          <button
            type="button"
            onClick={handleFitBounds}
            disabled={mappedRoutePoints.length === 0}
            className="bg-background/95 hover:bg-background disabled:opacity-50 text-foreground border border-border/70 shadow-sm h-7 px-2 rounded-lg text-xs font-medium flex items-center gap-1 transition"
            title="Fit route to view"
          >
            <RotateCcw className="h-3 w-3 text-primary" />
            <span>Fit</span>
          </button>
        </div>

        <div
          ref={mapContainerRef}
          className="w-full h-[280px] sm:h-[320px] z-0"
          aria-label={`Route planner map for ${destinationName}`}
        />

        <div className="bg-background/90 border-t border-border/60 px-3 py-1.5 flex items-center justify-between flex-wrap gap-2 text-[11px] text-muted-foreground">
          <div className="flex items-center gap-3">
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-500 inline-block" /> Start
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-sky-500 inline-block" /> Stops
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-rose-500 inline-block" /> Destination
            </span>
          </div>
          <span className="text-[10px] italic">
            {metrics?.isRoadRoute
              ? "Road route via OpenStreetMap / OSRM"
              : routeError
              ? "Straight-line fallback active"
              : "OpenStreetMap"}
          </span>
        </div>
      </div>

      {/* Notices & Error States */}
      {endpointLoading && (
        <div className="flex items-center gap-2 text-xs text-muted-foreground bg-muted/40 rounded-lg px-3 py-2">
          <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
          <span>Resolving destination coordinates for {destinationName}...</span>
        </div>
      )}

      {endpointError && (
        <div className="flex items-center gap-2 text-xs bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-200 rounded-lg px-3 py-2">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
          <span>{endpointError}</span>
        </div>
      )}

      {routeError && (
        <div className="flex items-center gap-2 text-xs bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-200 rounded-lg px-3 py-2">
          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
          <span>{routeError}</span>
        </div>
      )}

      {!routeState.origin && fallbackRoute?.distance_km && (
        <div className="flex items-center gap-2 text-xs bg-muted/40 border border-border/50 rounded-lg px-3 py-2 text-muted-foreground">
          <RouteIcon className="h-3.5 w-3.5 text-primary shrink-0" />
          <span>
            Saved trip overview: approx. {fallbackRoute.distance_km} km
            {fallbackRoute.eta_hours ? `, ${fallbackRoute.eta_hours} hours by road` : ""}.
            Enter a starting location below for a custom route.
          </span>
        </div>
      )}

      {/* Starting Location & Endpoint Controls */}
      <div className="grid sm:grid-cols-2 gap-3">
        {/* Origin Input with Autocomplete */}
        <div ref={originWrapperRef} className="relative space-y-1.5">
          <label className="text-xs font-medium flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-emerald-500 inline-block" />
            Starting Location
          </label>
          <div className="flex items-center gap-1.5">
            <div className="relative flex-1">
              <Input
                value={routeState.originQuery}
                onChange={(e) => {
                  const val = e.target.value;
                  onRouteStateChange((prev) => ({
                    ...prev,
                    originQuery: val,
                    origin: prev.origin && prev.origin.name === val ? prev.origin : null,
                  }));
                  setOriginDropdownOpen(true);
                  setOriginError(null);
                }}
                onFocus={() => {
                  if (routeState.originQuery.trim().length >= 2) {
                    setOriginDropdownOpen(true);
                  }
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    handleGeocodeOriginSubmit();
                  }
                }}
                placeholder="Search starting city or place..."
                className="h-8 text-xs pr-7"
              />
              {routeState.originQuery && (
                <button
                  type="button"
                  onClick={handleClearOrigin}
                  className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
                  aria-label="Clear starting location"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="h-8 px-2.5 text-xs"
              disabled={originSearching || !routeState.originQuery.trim()}
              onClick={handleGeocodeOriginSubmit}
            >
              {originSearching ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                "Set"
              )}
            </Button>
          </div>

          {originDropdownOpen && (originSuggestions.length > 0 || originSearching) && (
            <div className="absolute left-0 right-0 top-full mt-1 z-[500] bg-popover border border-border rounded-lg shadow-lg max-h-48 overflow-y-auto">
              {originSearching && originSuggestions.length === 0 ? (
                <div className="px-3 py-2 text-xs text-muted-foreground flex items-center gap-2">
                  <Loader2 className="h-3 w-3 animate-spin" /> Searching places...
                </div>
              ) : (
                originSuggestions.map((s, i) => (
                  <button
                    key={`${s.lat}-${s.lon}-${i}`}
                    type="button"
                    onClick={() => handleSelectOriginSuggestion(s)}
                    className="w-full text-left px-3 py-2 text-xs hover:bg-muted transition-colors border-b border-border/40 last:border-b-0 flex items-start gap-2"
                  >
                    <MapPin className="h-3.5 w-3.5 text-emerald-500 shrink-0 mt-0.5" />
                    <span className="line-clamp-2">{s.label}</span>
                  </button>
                ))
              )}
            </div>
          )}

          {originError && (
            <p className="text-[11px] text-destructive">{originError}</p>
          )}
        </div>

        {/* Auto-populated Destination Endpoint */}
        <div className="space-y-1.5">
          <label className="text-xs font-medium flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-rose-500 inline-block" />
            Destination Endpoint (Auto)
          </label>
          <div className="h-8 px-3 rounded-md border border-border/70 bg-muted/40 flex items-center justify-between text-xs">
            <span className="font-medium truncate">
              {destinationName}
              {destinationState ? `, ${destinationState}` : ""}
            </span>
            <Badge variant="secondary" className="text-[10px] py-0 px-1.5 shrink-0 ml-2">
              {routeState.endpoint?.lat !== null && routeState.endpoint?.lat !== undefined
                ? "Mapped"
                : endpointLoading
                ? "Locating..."
                : "Unmapped"}
            </Badge>
          </div>
        </div>
      </div>

      {/* Add Manual Intermediate Stop */}
      <div ref={stopWrapperRef} className="relative space-y-1.5">
        <label className="text-xs font-medium">Add Intermediate Stop</label>
        <div className="flex items-center gap-2">
          <Input
            value={manualStopQuery}
            onChange={(e) => {
              setManualStopQuery(e.target.value);
              setStopDropdownOpen(true);
              setStopError(null);
            }}
            onFocus={() => {
              if (manualStopQuery.trim().length >= 2) {
                setStopDropdownOpen(true);
              }
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                handleAddManualStop();
              }
            }}
            placeholder={`Add a custom stop near ${destinationName}...`}
            className="h-8 text-xs flex-1"
          />
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="h-8 text-xs gap-1"
            disabled={stopSearching || !manualStopQuery.trim()}
            onClick={handleAddManualStop}
          >
            {stopSearching ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Plus className="h-3.5 w-3.5" />
            )}
            Add Stop
          </Button>
        </div>

        {stopDropdownOpen && stopSuggestions.length > 0 && (
          <div className="absolute left-0 right-0 top-full mt-1 z-[500] bg-popover border border-border rounded-lg shadow-lg max-h-44 overflow-y-auto">
            {stopSuggestions.map((s, i) => (
              <button
                key={`${s.lat}-${s.lon}-${i}`}
                type="button"
                onClick={() => handleSelectStopSuggestion(s)}
                className="w-full text-left px-3 py-2 text-xs hover:bg-muted transition-colors border-b border-border/40 last:border-b-0 flex items-start gap-2"
              >
                <MapPin className="h-3.5 w-3.5 text-sky-500 shrink-0 mt-0.5" />
                <span className="line-clamp-2">{s.label}</span>
              </button>
            ))}
          </div>
        )}

        {stopError && (
          <p className="text-[11px] text-amber-700 dark:text-amber-300">{stopError}</p>
        )}
      </div>

      {/* Suggested Verified Landmarks & Attractions */}
      <div className="space-y-2">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <span className="text-xs font-semibold flex items-center gap-1.5">
            <Navigation className="h-3.5 w-3.5 text-primary" />
            Suggested Landmarks for {destinationName}
          </span>
          {attractions.length > 6 && (
            <div className="relative w-44">
              <Search className="h-3 w-3 absolute left-2 top-1/2 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={attractionFilter}
                onChange={(e) => setAttractionFilter(e.target.value)}
                placeholder="Filter landmarks..."
                className="h-7 pl-7 text-[11px]"
              />
            </div>
          )}
        </div>

        {attractionsLoading ? (
          <div className="text-xs text-muted-foreground flex items-center gap-2 py-2">
            <Loader2 className="h-3.5 w-3.5 animate-spin text-primary" />
            Loading verified landmarks...
          </div>
        ) : attractionsError ? (
          <p className="text-xs text-muted-foreground py-1">{attractionsError}</p>
        ) : filteredAttractions.length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 max-h-44 overflow-y-auto pr-1">
            {filteredAttractions.map((att, i) => {
              const isAdded = routeState.stops.some(
                (s) => s.name.trim().toLowerCase() === att.name.trim().toLowerCase()
              );
              return (
                <button
                  key={`${att.id ?? att.name}-${i}`}
                  type="button"
                  disabled={isAdded}
                  onClick={() => handleAddAttraction(att)}
                  className={`flex items-center justify-between gap-2 text-left rounded-lg border px-2.5 py-2 text-xs transition ${
                    isAdded
                      ? "bg-muted/70 border-border/60 opacity-65 cursor-not-allowed"
                      : "bg-background hover:bg-primary/5 hover:border-primary/40 border-border/70"
                  }`}
                >
                  <div className="min-w-0">
                    <p className="font-medium truncate">{att.name}</p>
                    <p className="text-[10px] text-muted-foreground truncate">
                      {[att.category || "Attraction", att.rating ? `${att.rating}★` : null]
                        .filter(Boolean)
                        .join(" · ")}
                    </p>
                  </div>
                  <span className="shrink-0 text-[10px] font-semibold text-primary flex items-center gap-0.5">
                    {isAdded ? (
                      <>
                        <Check className="h-3 w-3" /> Added
                      </>
                    ) : (
                      <>
                        <Plus className="h-3 w-3" /> Add
                      </>
                    )}
                  </span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="text-xs text-muted-foreground py-1">
            No verified landmarks available for {destinationName}. You can still add custom stops above.
          </p>
        )}
      </div>

      {/* Unmapped Stops Warning */}
      {unmappedStops.length > 0 && (
        <div className="flex items-start gap-2 text-xs bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-200 rounded-lg px-3 py-2">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-0.5" />
          <span>
            Unmapped stops ({unmappedStops.map((s) => s.name).join(", ")}) are kept in your list
            but excluded from the map polyline because verified coordinates are unavailable.
          </span>
        </div>
      )}

      {/* Ordered Route Sequence */}
      <div className="space-y-1.5">
        <span className="text-xs font-semibold">Route Sequence</span>
        <div className="space-y-1.5">
          {/* Origin row */}
          <div className="flex items-center justify-between gap-2 rounded-lg bg-emerald-500/5 border border-emerald-500/20 px-3 py-2 text-xs">
            <div className="flex items-center gap-2 min-w-0">
              <span className="h-5 w-5 rounded-full bg-emerald-500 text-white text-[10px] font-bold flex items-center justify-center shrink-0">
                S
              </span>
              <span className="truncate font-medium">
                {routeState.origin ? routeState.origin.name : "No starting location selected"}
              </span>
            </div>
            <Badge variant="outline" className="text-[10px] shrink-0">Start</Badge>
          </div>

          {/* Intermediate stops */}
          {routeState.stops.length > 0 ? (
            routeState.stops.map((stop, idx) => (
              <div
                key={stop.id}
                className="flex items-center justify-between gap-2 rounded-lg bg-muted/40 border border-border/60 px-3 py-2 text-xs"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="h-5 w-5 rounded-full bg-sky-500 text-white text-[10px] font-bold flex items-center justify-center shrink-0">
                    {idx + 1}
                  </span>
                  <div className="min-w-0">
                    <p className="font-medium truncate">{stop.name}</p>
                    {stop.lat === null || stop.lon === null ? (
                      <p className="text-[10px] text-amber-600 dark:text-amber-400">
                        Coordinates unavailable
                      </p>
                    ) : stop.category ? (
                      <p className="text-[10px] text-muted-foreground truncate">
                        {stop.category}
                      </p>
                    ) : null}
                  </div>
                </div>

                <div className="flex items-center gap-0.5 shrink-0">
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7"
                    disabled={idx === 0}
                    onClick={() => handleMoveStop(idx, "up")}
                    aria-label={`Move ${stop.name} up`}
                  >
                    <ArrowUp className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7"
                    disabled={idx === routeState.stops.length - 1}
                    onClick={() => handleMoveStop(idx, "down")}
                    aria-label={`Move ${stop.name} down`}
                  >
                    <ArrowDown className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-7 w-7 text-destructive hover:text-destructive"
                    onClick={() => handleRemoveStop(stop.id)}
                    aria-label={`Remove ${stop.name}`}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            ))
          ) : (
            <p className="text-[11px] text-muted-foreground px-3 py-1.5 border border-dashed border-border/60 rounded-lg">
              No intermediate stops added yet. Pick suggested landmarks or enter a custom stop above.
            </p>
          )}

          {/* Destination endpoint row */}
          <div className="flex items-center justify-between gap-2 rounded-lg bg-rose-500/5 border border-rose-500/20 px-3 py-2 text-xs">
            <div className="flex items-center gap-2 min-w-0">
              <span className="h-5 w-5 rounded-full bg-rose-500 text-white text-[10px] font-bold flex items-center justify-center shrink-0">
                D
              </span>
              <span className="truncate font-medium">
                {destinationName}
                {destinationState ? `, ${destinationState}` : ""}
              </span>
            </div>
            <Badge variant="outline" className="text-[10px] shrink-0">Destination</Badge>
          </div>
        </div>
      </div>
    </div>
  );
};
