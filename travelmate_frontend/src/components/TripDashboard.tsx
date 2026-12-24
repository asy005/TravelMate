import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { Checkbox } from "@/components/ui/checkbox";
import { convertBudgetData, saveTrip } from "@/lib/api";
import {
  DashboardRoutePlanner,
  DashboardRouteState,
  createEmptyRouteState,
} from "@/components/DashboardRoutePlanner";
import {
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
} from "@/components/ui/tabs";
import {
  MapPin,
  Cloud,
  Backpack,
  Wallet,
  Lightbulb,
  Star,
  CheckCircle2,
  Compass,
  CalendarDays,
  Users,
  Sparkles,
  BedDouble,
  AlertTriangle,
  Briefcase,
  Bookmark,
  BookmarkCheck,
  Check,
  PiggyBank,
} from "lucide-react";

interface TripDashboardProps {
  plan: Record<string, any>;
  sessionId?: string | null;
}

const SECTION_STAGGER_MS = 60;

const cleanLabel = (text?: string): string =>
  text ? text.replace(/^\s*\[demo\]\s*/i, "").replace(/\[demo\]/gi, "").trim() : "";

export const TripDashboard = ({ plan, sessionId }: TripDashboardProps) => {
  const navigate = useNavigate();
  const [checkedItems, setCheckedItems] = useState<Record<string, boolean>>({});
  const [selectedCurrency, setSelectedCurrency] = useState<string>("INR");
  const [convertedBudget, setConvertedBudget] = useState<any | null>(null);
  const [isConverting, setIsConverting] = useState<boolean>(false);
  const [conversionError, setConversionError] = useState<string | null>(null);
  const [isSaved, setIsSaved] = useState<boolean>(false);
  const [isSaving, setIsSaving] = useState<boolean>(false);

  const overview = plan.trip_overview || {};
  const destinations = plan.destinations || [];
  const canonicalSelected = plan.selected_destination || null;
  const primaryDest =
    (canonicalSelected
      ? destinations.find(
          (d: any) =>
            (canonicalSelected.destination_id && d.id === canonicalSelected.destination_id) ||
            (canonicalSelected.destination_name &&
              String(d.name || "").toLowerCase() === String(canonicalSelected.destination_name).toLowerCase())
        )
      : null) || destinations[0];
  const selectedDestName =
    canonicalSelected?.destination_name || overview.primary_destination || primaryDest?.name;
  const routeDestKey = `${primaryDest?.id ?? ""}|${selectedDestName ?? ""}|${primaryDest?.state ?? ""}`;
  const [routeState, setRouteState] = useState<DashboardRouteState>(() =>
    createEmptyRouteState(routeDestKey, overview.origin || "")
  );
  const effectiveRouteState =
    routeState.destinationKey === routeDestKey
      ? routeState
      : createEmptyRouteState(routeDestKey, overview.origin || "");
  const itinerary = plan.day_wise_itinerary || [];
  const budget = plan.budget;

  // Refresh dashboard route planner state whenever the selected destination changes
  useEffect(() => {
    setRouteState((prev) =>
      prev.destinationKey === routeDestKey
        ? prev
        : createEmptyRouteState(routeDestKey, overview.origin || "")
    );
  }, [routeDestKey, overview.origin]);

  useEffect(() => {
    setCheckedItems({});
    try {
      const saved: any[] = JSON.parse(localStorage.getItem("travelmate_saved_trips") || "[]");
      const exists = saved.some(
        (t) =>
          (sessionId && t.session_id === sessionId && (!selectedDestName || t.destination === selectedDestName || t.destination_name === selectedDestName)) ||
          (selectedDestName && (t.destination === selectedDestName || t.destination_name === selectedDestName))
      );
      setIsSaved(exists);
    } catch {
      setIsSaved(false);
    }
  }, [sessionId, selectedDestName, primaryDest?.id]);

  const handleSaveTrip = async () => {
    setIsSaving(true);
    const currentDest = overview.primary_destination || destinations[0]?.name || "Travel Plan";
    const sid = sessionId || `session_${Date.now()}`;
    const token = localStorage.getItem("travelmate_token") || localStorage.getItem("access_token");

    // 1. Save locally to travelmate_saved_trips
    try {
      const savedTrips: any[] = JSON.parse(localStorage.getItem("travelmate_saved_trips") || "[]");
      const filtered = savedTrips.filter((t) => t.session_id !== sid);
      filtered.unshift({
        session_id: sid,
        destination: currentDest,
        plan,
        saved_at: new Date().toISOString(),
      });
      localStorage.setItem("travelmate_saved_trips", JSON.stringify(filtered));
      setIsSaved(true);
    } catch (e) {
      console.warn("Could not save trip locally:", e);
    }

    // 2. If logged in, optionally sync to backend database
    if (token) {
      try {
        const primaryDestObj = destinations[0] || {};
        await saveTrip({
          destination_id: primaryDestObj.id || null,
          destination_name: currentDest,
          trip_title: `AI Trip to ${currentDest}`,
          trip_duration_days: overview.duration_days || 3,
          destination_data: primaryDestObj,
          itinerary: plan.day_wise_itinerary || null,
          packing_checklist: checkedItems,
          trip_preferences: {
            budget: overview.budget,
            travelers: overview.travelers,
            travel_style: overview.travel_style,
          },
          notes: primaryDestObj?.explanation || null,
        });
      } catch (err) {
        console.warn("Backend save skipped or failed, local save active:", err);
      }
    }

    setIsSaving(false);
  };

  useEffect(() => {
    if (selectedCurrency !== "INR" && budget) {
      setIsConverting(true);
      setConversionError(null);
      convertBudgetData(budget, selectedCurrency)
        .then((res) => setConvertedBudget(res))
        .catch((err) => setConversionError(err?.message || "Failed to convert currency"))
        .finally(() => setIsConverting(false));
    } else {
      setConvertedBudget(null);
      setConversionError(null);
    }
  }, [budget, selectedCurrency]);

  const handleCurrencyChange = (newCurrency: string) => {
    setSelectedCurrency(newCurrency);
  };

  const CURRENCIES = [
    { code: "INR", label: "₹ INR (Indian Rupee)" },
    { code: "USD", label: "$ USD (US Dollar)" },
    { code: "EUR", label: "€ EUR (Euro)" },
    { code: "GBP", label: "£ GBP (British Pound)" },
    { code: "AED", label: "AED (UAE Dirham)" },
    { code: "SGD", label: "S$ SGD (Singapore Dollar)" },
    { code: "AUD", label: "A$ AUD (Australian Dollar)" },
    { code: "CAD", label: "C$ CAD (Canadian Dollar)" },
    { code: "JPY", label: "¥ JPY (Japanese Yen)" },
    { code: "THB", label: "฿ THB (Thai Baht)" },
    { code: "MYR", label: "RM MYR (Malaysian Ringgit)" },
    { code: "CHF", label: "CHF (Swiss Franc)" },
    { code: "CNY", label: "¥ CNY (Chinese Yuan)" },
    { code: "SAR", label: "SAR (Saudi Riyal)" },
  ];
  const packing: string[] = plan.packing_list || [];
  const nearby: any[] = plan.nearby_attractions || [];
  const tips: string[] = plan.travel_tips || [];
  const route = plan.route;

  const selectedHotel = primaryDest?.selected_hotel || null;
  const selectedHotelDestId = primaryDest?.selected_hotel ? primaryDest.id : undefined;
  const selectedPackage = primaryDest?.selected_package || null;
  const selectedPackageDestId = primaryDest?.selected_package ? primaryDest.id : undefined;

  const goToHotel = (hotelId: number, destinationId: number) => {
    const params = new URLSearchParams();
    if (sessionId) params.set("session_id", sessionId);
    params.set("destination_id", String(destinationId));
    navigate(`/hotel/${hotelId}?${params.toString()}`);
  };

  const goToPackage = (packageId: number, destinationId: number) => {
    const params = new URLSearchParams();
    if (sessionId) params.set("session_id", sessionId);
    params.set("destination_id", String(destinationId));
    navigate(`/package/${packageId}?${params.toString()}`);
  };

  const packedCount = packing.filter((item) => checkedItems[item]).length;
  const packingPercent = packing.length > 0 ? Math.round((packedCount / packing.length) * 100) : 0;

  return (
    <div className="space-y-6 animate-fade-up">
      {/* ---- Trip Overview header ---- */}
      <Card className="p-6 bg-gradient-to-br from-primary/10 via-card to-coral/5 border border-white/20">
        <div className="flex items-start justify-between flex-wrap gap-4">
          <div>
            <p className="text-xs uppercase tracking-wide text-muted-foreground mb-1 flex items-center gap-1">
              <Sparkles className="h-3.5 w-3.5 text-coral" /> Your AI Journey Dashboard
            </p>
            <h2 className="text-3xl font-bold">
              Trip to {overview.primary_destination || "your destination"}
            </h2>
          </div>

          <div className="flex items-center gap-2">
            {isSaved ? (
              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => navigate("/saved-trips")}
                  className="text-xs font-semibold h-8 rounded-xl border-primary/30 text-primary hover:bg-primary/10 gap-1.5"
                >
                  <BookmarkCheck className="h-3.5 w-3.5" />
                  View Saved Trips
                </Button>
                <Badge className="bg-emerald-600/90 text-white border-0 text-xs py-1 px-2.5 flex items-center gap-1">
                  <Check className="h-3 w-3" /> Saved ✓
                </Badge>
              </div>
            ) : (
              <Button
                size="sm"
                onClick={handleSaveTrip}
                disabled={isSaving}
                className="text-xs font-semibold h-8 rounded-xl shadow-sm gap-1.5"
              >
                <Bookmark className="h-3.5 w-3.5" />
                {isSaving ? "Saving..." : "Save Trip"}
              </Button>
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-2 mt-4">
          {overview.duration_days && (
            <Badge variant="outline" className="flex items-center gap-1 font-normal">
              <CalendarDays className="h-3 w-3" /> {overview.duration_days} days
            </Badge>
          )}
          {overview.travelers && (
            <Badge variant="outline" className="flex items-center gap-1 font-normal">
              <Users className="h-3 w-3" /> {overview.travelers} traveler{overview.travelers > 1 ? "s" : ""}
            </Badge>
          )}
          {overview.budget && (
            <Badge variant="outline" className="flex items-center gap-1 font-normal">
              <Wallet className="h-3 w-3" /> {overview.budget} budget
            </Badge>
          )}
          {overview.travel_style && (
            <Badge variant="outline" className="flex items-center gap-1 font-normal capitalize">
              <Compass className="h-3 w-3" /> {overview.travel_style}
            </Badge>
          )}
        </div>

        {primaryDest?.explanation && (
          <>
            <Separator className="my-4" />
            <div>
              <p className="text-xs font-medium text-muted-foreground mb-1">
                Why we picked {primaryDest.name}
              </p>
              <p className="text-sm leading-relaxed">{primaryDest.explanation}</p>
            </div>
          </>
        )}
      </Card>

      {/* ---- Selected hotel (or prompt to pick one) ---- */}
      {selectedHotel ? (
        <Card className="p-4 bg-card/95 backdrop-blur-md border border-primary/30 flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-full bg-primary/15 flex items-center justify-center">
              <BedDouble className="h-5 w-5 text-primary" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground flex items-center gap-1">
                <CheckCircle2 className="h-3 w-3 text-primary" /> Selected stay
              </p>
              <p className="font-semibold">{cleanLabel(selectedHotel.name)}</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-sm text-muted-foreground">
              {selectedHotel.price_per_night ? `₹${selectedHotel.price_per_night}/night` : ""}
              {selectedHotel.star_rating ? ` · ${selectedHotel.star_rating}★` : ""}
            </span>
            <Button
              size="sm"
              variant="hero"
              onClick={() => {
                const params = new URLSearchParams();
                if (sessionId) params.set("session_id", sessionId);
                if (selectedHotelDestId) params.set("destination_id", String(selectedHotelDestId));
                navigate(`/booking/${selectedHotel.id}?${params.toString()}`);
              }}
            >
              Book Now
            </Button>
          </div>
        </Card>
      ) : (
        primaryDest?.recommended_hotels?.length > 0 && (
          <Card className="p-4 bg-muted/30 border border-white/10">
            <p className="text-sm text-muted-foreground mb-2">
              No hotel selected yet — pick one to complete your dashboard.
            </p>
            <div className="flex flex-wrap gap-2">
              {primaryDest.recommended_hotels.map((hotel: any) => (
                <button
                  key={hotel.id}
                  onClick={() => goToHotel(hotel.id, primaryDest.id)}
                  className="text-xs bg-card hover:bg-muted transition-colors rounded-lg px-3 py-2 border border-white/10"
                >
                  {hotel.name}
                  {hotel.price_per_night ? ` · ₹${hotel.price_per_night}/night` : ""}
                </button>
              ))}
            </div>
          </Card>
        )
      )}

      {/* ---- Selected package (or prompt to pick one) ---- */}
      {selectedPackage ? (
        <Card className="p-4 bg-card/95 backdrop-blur-md border border-coral/30 flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-full bg-coral/15 flex items-center justify-center">
              <Briefcase className="h-5 w-5 text-coral" />
            </div>
            <div>
              <p className="text-xs text-muted-foreground flex items-center gap-1">
                <CheckCircle2 className="h-3 w-3 text-coral" /> Selected package
              </p>
              <p className="font-semibold">{cleanLabel(selectedPackage.title)}</p>
              {selectedPackage.partner_name && (
                <p className="text-xs text-muted-foreground">by {cleanLabel(selectedPackage.partner_name)}</p>
              )}
            </div>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-sm text-muted-foreground">
              {selectedPackage.price_per_package ? `₹${selectedPackage.price_per_package}/package` : ""}
              {selectedPackage.duration_days ? ` · ${selectedPackage.duration_days} days` : ""}
            </span>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                const params = new URLSearchParams();
                if (sessionId) params.set("session_id", sessionId);
                if (selectedPackageDestId) params.set("destination_id", String(selectedPackageDestId));
                navigate(`/package/${selectedPackage.id}?${params.toString()}`);
              }}
            >
              View Details
            </Button>
          </div>
        </Card>
      ) : (
        primaryDest?.recommended_packages?.length > 0 && (
          <Card className="p-4 bg-muted/30 border border-white/10">
            <div className="flex items-center gap-2 mb-3">
              <Briefcase className="h-4 w-4 text-coral" />
              <p className="text-sm font-medium">Tour Packages for This Trip</p>
              <Badge variant="outline" className="text-xs ml-auto">
                {primaryDest.recommended_packages.length} option{primaryDest.recommended_packages.length > 1 ? "s" : ""}
              </Badge>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {primaryDest.recommended_packages.map((pkg: any) => (
                <div
                  key={pkg.id}
                  className="bg-card rounded-xl border border-white/10 p-4 flex flex-col gap-2 hover:border-coral/40 transition-colors cursor-pointer group"
                  onClick={() => goToPackage(pkg.id, primaryDest.id)}
                >
                  {/* Package header */}
                  <div className="flex items-start justify-between gap-2">
                    <p className="font-semibold text-sm leading-snug line-clamp-2 group-hover:text-coral transition-colors">
                      {cleanLabel(pkg.title)}
                    </p>
                    {pkg.rating && (
                      <span className="flex items-center gap-0.5 text-xs text-yellow-500 shrink-0">
                        <Star className="h-3 w-3 fill-yellow-400 text-yellow-400" />
                        {pkg.rating}
                      </span>
                    )}
                  </div>

                  {/* Provider */}
                  {pkg.partner_name && (
                    <p className="text-xs text-muted-foreground flex items-center gap-1">
                      <Briefcase className="h-3 w-3" /> {cleanLabel(pkg.partner_name)}
                    </p>
                  )}

                  {/* Badges */}
                  <div className="flex flex-wrap gap-1 mt-1">
                    {pkg.price_per_package && (
                      <Badge variant="outline" className="text-xs font-medium text-coral border-coral/30 bg-coral/5">
                        ₹{Number(pkg.price_per_package).toLocaleString()}
                      </Badge>
                    )}
                    {pkg.duration_days && (
                      <Badge variant="outline" className="text-xs">
                        <CalendarDays className="h-3 w-3 mr-0.5" />{pkg.duration_days}d
                      </Badge>
                    )}
                    {pkg.category && (
                      <Badge variant="secondary" className="text-xs capitalize">
                        {pkg.category.replace("_", " ")}
                      </Badge>
                    )}
                  </div>

                  {/* Key inclusions */}
                  {pkg.amenities?.length > 0 && (
                    <div className="flex flex-wrap gap-1 mt-auto pt-1">
                      {pkg.amenities.slice(0, 3).map((a: string) => (
                        <span key={a} className="text-[10px] text-muted-foreground bg-muted/60 rounded px-1.5 py-0.5">
                          {a.trim()}
                        </span>
                      ))}
                      {pkg.amenities.length > 3 && (
                        <span className="text-[10px] text-muted-foreground">+{pkg.amenities.length - 3} more</span>
                      )}
                    </div>
                  )}

                  {/* CTA */}
                  <button
                    className="mt-2 w-full text-xs py-1.5 rounded-lg bg-coral/10 text-coral hover:bg-coral/20 transition-colors font-medium border border-coral/20"
                    onClick={(e) => { e.stopPropagation(); goToPackage(pkg.id, primaryDest.id); }}
                  >
                    View &amp; Select
                  </button>
                </div>
              ))}
            </div>
            <p className="text-xs text-muted-foreground mt-3 flex items-center gap-1">
              <AlertTriangle className="h-3 w-3" />
              Packages are listed by registered partners. Selecting a package personalizes your itinerary and updates your budget estimate. Online booking is not yet available — contact the partner directly.
            </p>
          </Card>
        )
      )}

      {/* ---- Unified tabbed dashboard ---- */}
      <Card className="p-4 sm:p-6 bg-card/95 backdrop-blur-md border border-white/20">
        <Tabs defaultValue="itinerary" className="w-full">
          <TabsList className="flex flex-wrap h-auto gap-1 bg-muted/60 mb-4">
            <TabsTrigger value="itinerary">Itinerary</TabsTrigger>
            <TabsTrigger value="budget">Budget</TabsTrigger>
            <TabsTrigger value="weather">Weather</TabsTrigger>
            <TabsTrigger value="packing">Packing</TabsTrigger>
            <TabsTrigger value="nearby">Nearby</TabsTrigger>
            <TabsTrigger value="route">Route</TabsTrigger>
          </TabsList>

          {/* Itinerary */}
          <TabsContent value="itinerary" className="animate-fade-up">
            {itinerary.length > 0 ? (
              <div className="space-y-3">
                {itinerary.map((day: any, i: number) => (
                  <div
                    key={day.day}
                    style={{ animationDelay: `${i * SECTION_STAGGER_MS}ms` }}
                    className="flex flex-col gap-2 bg-muted/40 rounded-xl p-3.5 border border-white/10 animate-fade-up"
                  >
                    <div className="flex items-center gap-2.5">
                      <Badge className="shrink-0">Day {day.day}</Badge>
                      <span className="text-sm font-semibold">
                        {day.title || `Day ${day.day} in ${selectedDestName || "your destination"}`}
                      </span>
                    </div>
                    {day.morning || day.afternoon || day.evening ? (
                      <div className="grid sm:grid-cols-2 gap-2 text-xs text-muted-foreground pl-1">
                        {day.morning && (
                          <div className="bg-background/50 rounded-lg p-2 border border-white/5">
                            <span className="font-semibold text-foreground">Morning ({day.morning.time || "08:30 AM – 12:00 PM"}): </span>
                            <span>{day.morning.activity}</span>
                          </div>
                        )}
                        {day.lunch_break && (
                          <div className="bg-background/50 rounded-lg p-2 border border-white/5">
                            <span className="font-semibold text-foreground">Lunch ({day.lunch_break.time || "12:30 PM – 01:30 PM"}): </span>
                            <span>{day.lunch_break.suggestion}</span>
                          </div>
                        )}
                        {day.afternoon && (
                          <div className="bg-background/50 rounded-lg p-2 border border-white/5">
                            <span className="font-semibold text-foreground">Afternoon ({day.afternoon.time || "02:00 PM – 05:00 PM"}): </span>
                            <span>{day.afternoon.activity}</span>
                          </div>
                        )}
                        {day.evening && (
                          <div className="bg-background/50 rounded-lg p-2 border border-white/5">
                            <span className="font-semibold text-foreground">Evening ({day.evening.time || "05:30 PM – 08:00 PM"}): </span>
                            <span>{day.evening.activity}</span>
                          </div>
                        )}
                        {day.travel_tip && (
                          <div className="sm:col-span-2 text-[11px] text-primary/90 pt-0.5">
                            Tip: {day.travel_tip}
                          </div>
                        )}
                      </div>
                    ) : (
                      <p className="text-sm">{day.summary}</p>
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">No itinerary generated yet.</p>
            )}

            {tips.length > 0 && (
              <>
                <Separator className="my-4" />
                <h4 className="text-sm font-semibold mb-2 flex items-center gap-2">
                  <Lightbulb className="h-4 w-4 text-coral" /> Travel Tips
                </h4>
                <ul className="list-disc list-inside space-y-1 text-sm text-muted-foreground">
                  {tips.map((tip: string, i: number) => (
                    <li key={i}>{tip}</li>
                  ))}
                </ul>
              </>
            )}
          </TabsContent>

          {/* Budget */}
          <TabsContent value="budget" className="animate-fade-up">
            {budget ? (
              <>
                <div className="flex items-center justify-between flex-wrap gap-3 mb-4">
                  <div className="flex items-center gap-2 flex-wrap">
                    <Badge
                      className={
                        budget.status === "Within Budget"
                          ? "bg-green-600 hover:bg-green-600"
                          : budget.status === "Near Budget Limit"
                          ? "bg-amber-500 hover:bg-amber-500"
                          : "bg-destructive hover:bg-destructive"
                      }
                    >
                      {budget.status === "Within Budget" && <CheckCircle2 className="h-3 w-3 mr-1" />}
                      {budget.status === "Near Budget Limit" && <AlertTriangle className="h-3 w-3 mr-1" />}
                      {budget.status === "Over Budget" && <AlertTriangle className="h-3 w-3 mr-1" />}
                      {budget.status}
                    </Badge>
                    {budget.optimization_method === "scipy_linprog" && (
                      <Badge variant="outline" className="text-xs bg-primary/10 border-primary/20 text-primary">
                        <Sparkles className="h-3 w-3 mr-1" /> LP Optimized
                      </Badge>
                    )}
                  </div>

                  {/* Currency Selector */}
                  <div className="flex items-center gap-2">
                    <span className="text-xs text-muted-foreground font-medium">Currency:</span>
                    <select
                      value={selectedCurrency}
                      onChange={(e) => handleCurrencyChange(e.target.value)}
                      disabled={isConverting}
                      className="text-xs rounded-lg border border-input bg-background px-2.5 py-1.5 shadow-sm focus:outline-none focus:ring-1 focus:ring-ring font-medium"
                    >
                      {CURRENCIES.map((c) => (
                        <option key={c.code} value={c.code}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                    {isConverting && <span className="text-xs text-muted-foreground animate-pulse">Converting...</span>}
                  </div>
                </div>

                {/* Conversion metadata bar (when non-INR currency is active) */}
                {convertedBudget && selectedCurrency !== "INR" && (
                  <div className="bg-muted/50 rounded-xl p-3 mb-4 text-xs flex flex-wrap items-center justify-between gap-2 border border-border/50">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-foreground">
                        Rate: 1 INR = {convertedBudget.exchange_rate} {convertedBudget.currency}
                      </span>
                      <span className="text-muted-foreground">
                        Source: {convertedBudget.rate_source}
                      </span>
                      <span className="text-muted-foreground">
                        ({convertedBudget.rate_timestamp})
                      </span>
                    </div>
                    {convertedBudget.is_stale_rate ? (
                      <Badge variant="outline" className="text-amber-500 border-amber-500/50 bg-amber-500/10">
                        {convertedBudget.stale_warning || "Cached rates (provider temporarily unreachable)"}
                      </Badge>
                    ) : (
                      <Badge variant="outline" className="text-green-600 border-green-600/50 bg-green-600/10">
                        ✓ Live Provider Rates
                      </Badge>
                    )}
                  </div>
                )}

                {conversionError && (
                  <div className="bg-destructive/10 text-destructive rounded-xl p-3 mb-4 text-xs">
                    {conversionError}
                  </div>
                )}

                <div className="flex items-center justify-between mb-4">
                  <span className="text-xs text-muted-foreground">
                    Total budget:{" "}
                    {convertedBudget && selectedCurrency !== "INR" ? (
                      <span className="font-semibold text-foreground">
                        {convertedBudget.currency_symbol}
                        {Number(convertedBudget.converted_total_budget).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}{" "}
                        <span className="text-muted-foreground font-normal">(₹{Number(budget.total_budget).toLocaleString()} INR)</span>
                      </span>
                    ) : (
                      <span className="font-semibold text-foreground">₹{Number(budget.total_budget).toLocaleString()}</span>
                    )}
                    {budget.budget_source === "implied" ? " (estimated from tier)" : ""}
                  </span>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-sm mb-4">
                  {Object.entries(budget.breakdown || {}).map(([key, value]) => {
                    const convertedVal = convertedBudget?.converted_breakdown?.[key];
                    const symbol = convertedBudget && selectedCurrency !== "INR" ? convertedBudget.currency_symbol : "₹";
                    return (
                      <div
                        key={key}
                        className="bg-muted/40 rounded-xl p-3 border border-white/10 text-center"
                      >
                        <p className="text-muted-foreground capitalize text-xs mb-1">
                          {key.replace("_", " ")}
                        </p>
                        <p className="font-semibold">
                          {symbol}
                          {convertedBudget && selectedCurrency !== "INR"
                            ? Number(convertedVal ?? 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
                            : Number(value).toLocaleString()}
                        </p>
                        {convertedBudget && selectedCurrency !== "INR" && (
                          <p className="text-[10px] text-muted-foreground mt-0.5">
                            ₹{Number(value).toLocaleString()} INR
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>

                <div className="grid sm:grid-cols-3 gap-3 mb-4">
                  <div className="flex flex-col justify-center bg-primary/10 rounded-xl p-4">
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium">Estimated total</span>
                      <span className="text-lg font-bold">
                        {convertedBudget && selectedCurrency !== "INR"
                          ? `${convertedBudget.currency_symbol}${Number(convertedBudget.converted_estimated_total).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                          : `₹${Number(budget.estimated_total).toLocaleString()}`}
                      </span>
                    </div>
                    {convertedBudget && selectedCurrency !== "INR" && (
                      <span className="text-xs text-muted-foreground text-right mt-0.5">
                        Original: ₹{Number(budget.estimated_total).toLocaleString()} INR
                      </span>
                    )}
                  </div>

                  <div className="flex flex-col justify-center bg-muted/40 rounded-xl p-4 border border-white/10">
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Per traveler</span>
                      <span className="font-semibold">
                        {convertedBudget && selectedCurrency !== "INR"
                          ? `${convertedBudget.currency_symbol}${Number(convertedBudget.converted_cost_per_traveler).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                          : `₹${Number(budget.cost_per_traveler).toLocaleString()}`}
                      </span>
                    </div>
                    {convertedBudget && selectedCurrency !== "INR" && (
                      <span className="text-xs text-muted-foreground text-right mt-0.5">
                        ₹{Number(budget.cost_per_traveler).toLocaleString()} INR
                      </span>
                    )}
                  </div>

                  <div className="flex flex-col justify-center bg-muted/40 rounded-xl p-4 border border-white/10">
                    <div className="flex items-center justify-between">
                      <span className="text-sm">Per day</span>
                      <span className="font-semibold">
                        {convertedBudget && selectedCurrency !== "INR"
                          ? `${convertedBudget.currency_symbol}${Number(convertedBudget.converted_cost_per_day).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                          : `₹${Number(budget.cost_per_day).toLocaleString()}`}
                      </span>
                    </div>
                    {convertedBudget && selectedCurrency !== "INR" && (
                      <span className="text-xs text-muted-foreground text-right mt-0.5">
                        ₹{Number(budget.cost_per_day).toLocaleString()} INR
                      </span>
                    )}
                  </div>
                </div>

                <div
                  className={`flex items-center justify-between rounded-xl p-3 text-sm ${
                    budget.remaining_budget < 0
                      ? "bg-destructive/10 text-destructive"
                      : "bg-green-500/10 text-green-700 dark:text-green-400"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    {budget.remaining_budget > 0 && (
                      <PiggyBank className="h-4 w-4 shrink-0" />
                    )}
                    <div>
                      <span className="font-medium">
                        {budget.remaining_budget < 0
                          ? "Over by"
                          : budget.remaining_budget > 0
                          ? "Potential savings"
                          : "Remaining budget"}
                      </span>
                      {budget.remaining_budget > 0 && Number(budget.total_budget) > 0 && (
                        <p className="text-[11px] opacity-80">
                          {typeof budget.savings_pct === "number"
                            ? `${budget.savings_pct}% under your spending limit`
                            : `${Math.round((Number(budget.remaining_budget) / Number(budget.total_budget)) * 1000) / 10}% under your spending limit`}
                        </p>
                      )}
                    </div>
                  </div>
                  <div className="text-right">
                    <span className="font-semibold">
                      {convertedBudget && selectedCurrency !== "INR"
                        ? `${convertedBudget.currency_symbol}${Math.abs(
                            Number(
                              budget.remaining_budget > 0
                                ? convertedBudget.converted_potential_savings ??
                                    convertedBudget.converted_remaining_budget
                                : convertedBudget.converted_remaining_budget
                            )
                          ).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
                        : `₹${Math.abs(
                            Number(
                              budget.remaining_budget > 0
                                ? budget.potential_savings ?? budget.remaining_budget
                                : budget.remaining_budget
                            )
                          ).toLocaleString()}`}
                    </span>
                    {convertedBudget && selectedCurrency !== "INR" && (
                      <span className="text-xs ml-1.5 opacity-80">
                        (₹{Math.abs(Number(budget.remaining_budget)).toLocaleString()} INR)
                      </span>
                    )}
                  </div>
                </div>

                {Array.isArray(budget.compatibility_warnings) && budget.compatibility_warnings.length > 0 && (
                  <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-3 mt-4 text-xs text-amber-700 dark:text-amber-300 space-y-1">
                    {budget.compatibility_warnings.map((w: string, idx: number) => (
                      <p key={idx} className="flex items-center gap-1.5">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                        <span>{w}</span>
                      </p>
                    ))}
                  </div>
                )}

                {/* Planning Disclaimer */}
                <p className="text-xs text-muted-foreground/80 mt-4 italic border-t pt-2 border-border/40">
                  * {budget.disclaimer || "Estimates are for planning purposes only and not confirmed booking prices. Actual costs may vary based on seasonal rates, availability, and specific vendor selections."}
                </p>

                {budget.status === "Over Budget" && budget.alternative_hotels?.length > 0 && (
                  <>
                    <Separator className="my-4" />
                    <h4 className="text-sm font-semibold mb-2 flex items-center gap-2">
                      <AlertTriangle className="h-4 w-4 text-amber-500" /> This hotel puts you over budget — try instead:
                    </h4>
                    <div className="flex flex-wrap gap-2">
                      {budget.alternative_hotels.map((hotel: any) =>
                        primaryDest ? (
                          <button
                            key={hotel.id}
                            onClick={() => goToHotel(hotel.id, primaryDest.id)}
                            className="text-xs bg-card hover:bg-muted transition-colors rounded-lg px-3 py-2 border border-white/10"
                          >
                            {hotel.name}
                            {hotel.price_per_night ? ` · ₹${hotel.price_per_night}/night` : ""}
                          </button>
                        ) : null
                      )}
                    </div>
                  </>
                )}
              </>
            ) : (
              <p className="text-sm text-muted-foreground">No budget estimate available.</p>
            )}
          </TabsContent>

          {/* Weather */}
          <TabsContent value="weather" className="animate-fade-up">
            {primaryDest?.weather ? (
              <div className="flex items-center justify-between bg-muted/40 rounded-xl p-4 border border-white/10">
                <div className="flex items-center gap-2">
                  <Cloud className="h-4 w-4 text-sky" />
                  <span className="text-sm font-medium">
                    {primaryDest.name}{primaryDest.state ? `, ${primaryDest.state}` : ""}
                  </span>
                </div>
                <span className="text-sm text-muted-foreground">
                  {primaryDest.weather.description}, {Math.round(primaryDest.weather.temp)}°C
                </span>
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                Weather data for {selectedDestName || "this destination"} is currently unavailable.
              </p>
            )}
          </TabsContent>

          {/* Packing */}
          <TabsContent value="packing" className="animate-fade-up">
            {packing.length > 0 ? (
              <>
                <div className="flex items-center justify-between mb-3">
                  <span className="text-xs text-muted-foreground">
                    {packedCount}/{packing.length} packed
                  </span>
                  <span className="text-xs font-semibold text-primary">{packingPercent}%</span>
                </div>
                <div className="grid sm:grid-cols-2 gap-2">
                  {packing.map((item) => (
                    <label
                      key={item}
                      className="flex items-center gap-2 bg-muted/40 rounded-lg px-3 py-2 border border-white/10 cursor-pointer"
                    >
                      <Checkbox
                        checked={!!checkedItems[item]}
                        onCheckedChange={(val) =>
                          setCheckedItems((prev) => ({ ...prev, [item]: !!val }))
                        }
                      />
                      <span
                        className={`text-sm ${checkedItems[item] ? "line-through text-muted-foreground" : ""}`}
                      >
                        {item}
                      </span>
                    </label>
                  ))}
                </div>
              </>
            ) : (
              <p className="text-sm text-muted-foreground">No packing list generated yet.</p>
            )}
          </TabsContent>

          {/* Nearby */}
          <TabsContent value="nearby" className="animate-fade-up">
            {nearby.length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {nearby.map((a: any, i: number) => (
                  <Badge key={i} variant="outline" className="font-normal flex items-center gap-1">
                    <MapPin className="h-3 w-3" />
                    {a.name}
                    {a.distance_m ? ` · ${Math.round(a.distance_m)}m` : ""}
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground">
                No nearby attractions found for this destination yet.
              </p>
            )}
          </TabsContent>

          {/* Route */}
          <TabsContent value="route" className="animate-fade-up">
            <DashboardRoutePlanner
              key={routeDestKey}
              destinationKey={routeDestKey}
              destinationId={canonicalSelected?.destination_id ?? primaryDest?.id ?? null}
              destinationName={selectedDestName || "Destination"}
              destinationState={canonicalSelected?.state ?? primaryDest?.state ?? null}
              destinationCountry={canonicalSelected?.country ?? primaryDest?.country ?? "India"}
              destinationLat={
                canonicalSelected?.lat ??
                canonicalSelected?.latitude ??
                primaryDest?.lat ??
                primaryDest?.latitude ??
                null
              }
              destinationLon={
                canonicalSelected?.lon ??
                canonicalSelected?.longitude ??
                primaryDest?.lon ??
                primaryDest?.longitude ??
                null
              }
              initialAttractions={primaryDest?.attractions || []}
              fallbackRoute={route}
              routeState={effectiveRouteState}
              onRouteStateChange={setRouteState}
            />
          </TabsContent>
        </Tabs>
      </Card>
    </div>
  );
};
