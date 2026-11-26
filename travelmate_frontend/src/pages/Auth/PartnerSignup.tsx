import { useState, useContext } from "react";
import { Link } from "react-router-dom";
import { AuthContext } from "@/hooks/AuthContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card } from "@/components/ui/card";
import {
  Building2,
  Mail,
  Lock,
  Phone,
  MapPin,
  FileText,
  Eye,
  EyeOff,
  AlertCircle,
  ChevronDown,
  ArrowLeft,
} from "lucide-react";
import { useToast } from "@/hooks/use-toast";
import { partnerSignup } from "@/lib/api";

const PARTNER_TYPES = [
  { value: "hotel", label: "Hotel" },
  { value: "homestay", label: "Homestay" },
  { value: "resort", label: "Resort" },
  { value: "travel_agency", label: "Travel Agency" },
  { value: "tour_operator", label: "Tour Operator" },
  { value: "local_guide", label: "Local Guide" },
];

const PartnerSignup = () => {
  const { login } = useContext(AuthContext);
  const { toast } = useToast();

  const [form, setForm] = useState({
    business_name: "",
    email: "",
    password: "",
    confirm_password: "",
    partner_type: "",
    contact_phone: "",
    description: "",
    address: "",
    city: "",
    state: "",
    postal_code: "",
  });

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);

  const handleChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>
  ) => {
    setForm({ ...form, [e.target.name]: e.target.value });
    if (error) setError("");
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (loading) return;

    // Client-side validation
    if (!form.partner_type) {
      setError("Please select your business type.");
      return;
    }
    if (form.password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }
    if (form.password !== form.confirm_password) {
      setError("Passwords do not match.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const { confirm_password, ...payload } = form;
      const data = await partnerSignup(payload);

      const token = data.token || data.access_token;
      const refreshToken = data.refresh_token || data.refreshToken;

      if (!token) {
        setError("Your partner account was created, but automatic sign-in could not be completed. Please sign in.");
        toast({ title: "Account created", description: "Please sign in to continue." });
        window.location.href = "/partner/login";
        return;
      }

      login(token, refreshToken, data.role, data.email, data.username);

      toast({
        title: "Partner account created!",
        description: "Redirecting to your Partner Dashboard...",
      });

      window.location.href = "/partner/dashboard";
    } catch (err: any) {
      const message = err?.message || "Unable to connect to the server. Please try again.";
      setError(message);
      toast({ title: "Registration failed", description: message, variant: "destructive" });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-6 py-24">
      <Card className="w-full max-w-lg p-8 bg-card/95 backdrop-blur-md border border-white/20 shadow-xl animate-fade-up">
        {/* Back to role selection */}
        <Link
          to="/signup"
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-primary transition-colors mb-5"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to role selection
        </Link>

        {/* Header */}
        <div className="flex flex-col items-center mb-6 text-center">
          <div className="h-12 w-12 rounded-full bg-amber-500/15 flex items-center justify-center mb-3 ring-2 ring-amber-500/20">
            <Building2 className="h-6 w-6 text-amber-600 dark:text-amber-400" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight">Register Your Business</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Join TravelMate as a Travel Partner
          </p>
        </div>

        {/* Error */}
        {error && (
          <div
            role="alert"
            className="flex items-start gap-2.5 p-3 mb-4 text-xs bg-destructive/10 text-destructive border border-destructive/20 rounded-xl animate-fade-up"
          >
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span className="leading-relaxed">{error}</span>
          </div>
        )}

        <form className="space-y-4" onSubmit={handleSubmit}>
          {/* Business Name */}
          <div>
            <Label htmlFor="business_name">Business Name *</Label>
            <div className="relative mt-1">
              <Building2 className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="business_name"
                name="business_name"
                placeholder="Your Hotel / Business Name"
                value={form.business_name}
                onChange={handleChange}
                className="pl-9"
                required
              />
            </div>
          </div>

          {/* Business Type */}
          <div>
            <Label htmlFor="partner_type">Business Type *</Label>
            <div className="relative mt-1">
              <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground pointer-events-none" />
              <select
                id="partner_type"
                name="partner_type"
                value={form.partner_type}
                onChange={handleChange}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 appearance-none pr-9"
                required
              >
                <option value="" disabled>Select business type</option>
                {PARTNER_TYPES.map((pt) => (
                  <option key={pt.value} value={pt.value}>
                    {pt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Email */}
          <div>
            <Label htmlFor="email">Business Email *</Label>
            <div className="relative mt-1">
              <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="email"
                name="email"
                type="email"
                autoComplete="email"
                placeholder="partner@company.com"
                value={form.email}
                onChange={handleChange}
                className="pl-9"
                required
              />
            </div>
          </div>

          {/* Password */}
          <div>
            <Label htmlFor="password">Password *</Label>
            <div className="relative mt-1">
              <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="password"
                name="password"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                placeholder="Min. 6 characters"
                value={form.password}
                onChange={handleChange}
                className="pl-9 pr-10"
                required
                minLength={6}
              />
              <button
                type="button"
                tabIndex={-1}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground transition-colors"
                onClick={() => setShowPassword(!showPassword)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Confirm Password */}
          <div>
            <Label htmlFor="confirm_password">Confirm Password *</Label>
            <div className="relative mt-1">
              <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="confirm_password"
                name="confirm_password"
                type={showConfirm ? "text" : "password"}
                autoComplete="new-password"
                placeholder="Re-enter password"
                value={form.confirm_password}
                onChange={handleChange}
                className="pl-9 pr-10"
                required
                minLength={6}
              />
              <button
                type="button"
                tabIndex={-1}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground transition-colors"
                onClick={() => setShowConfirm(!showConfirm)}
                aria-label={showConfirm ? "Hide password" : "Show password"}
              >
                {showConfirm ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          {/* Phone (optional) */}
          <div>
            <Label htmlFor="contact_phone">Phone <span className="text-muted-foreground text-xs">(optional)</span></Label>
            <div className="relative mt-1">
              <Phone className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="contact_phone"
                name="contact_phone"
                type="tel"
                autoComplete="tel"
                placeholder="+91 98765 43210"
                value={form.contact_phone}
                onChange={handleChange}
                className="pl-9"
              />
            </div>
          </div>

          {/* Description (optional) */}
          <div>
            <Label htmlFor="description">Description <span className="text-muted-foreground text-xs">(optional)</span></Label>
            <div className="relative mt-1">
              <FileText className="absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
              <textarea
                id="description"
                name="description"
                placeholder="Brief description of your business"
                value={form.description}
                onChange={handleChange}
                rows={3}
                className="flex w-full rounded-md border border-input bg-background pl-9 px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 resize-none"
              />
            </div>
          </div>

          {/* Location fields (optional, inline grid) */}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label htmlFor="city">City <span className="text-muted-foreground text-xs">(opt.)</span></Label>
              <div className="relative mt-1">
                <MapPin className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input
                  id="city"
                  name="city"
                  placeholder="City"
                  value={form.city}
                  onChange={handleChange}
                  className="pl-9"
                />
              </div>
            </div>
            <div>
              <Label htmlFor="state">State <span className="text-muted-foreground text-xs">(opt.)</span></Label>
              <Input
                id="state"
                name="state"
                placeholder="State"
                value={form.state}
                onChange={handleChange}
                className="mt-1"
              />
            </div>
          </div>

          <Button
            type="submit"
            variant="hero"
            className="w-full h-11 bg-gradient-to-r from-amber-600 to-amber-700 hover:from-amber-700 hover:to-amber-800 text-white"
            disabled={loading}
          >
            {loading ? "Creating Partner Account..." : "Register as Travel Partner"}
          </Button>
        </form>

        <div className="mt-6 pt-5 border-t border-white/10 space-y-2.5 text-center text-xs text-muted-foreground">
          <p>
            Already a partner?{" "}
            <Link
              to="/partner/login"
              className="font-medium text-foreground underline hover:text-primary transition-colors"
            >
              Sign in to Partner Portal
            </Link>
          </p>
          <p>
            Looking to travel instead?{" "}
            <Link
              to="/signup/traveler"
              className="text-primary underline hover:opacity-80 transition-opacity"
            >
              Create a Traveler account
            </Link>
          </p>
        </div>
      </Card>
    </div>
  );
};

export default PartnerSignup;
