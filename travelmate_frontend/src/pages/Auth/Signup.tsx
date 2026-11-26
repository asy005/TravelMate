import { useState, useContext } from "react";
import { Link } from "react-router-dom";
import { AuthContext } from "@/hooks/AuthContext";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Card } from "@/components/ui/card";
import { User, Mail, Lock, UserPlus, AlertCircle, ArrowLeft } from "lucide-react";
import { useToast } from "@/hooks/use-toast";
import { signupUser } from "@/lib/api";

const Signup = () => {
  const { login } = useContext(AuthContext);
  const { toast } = useToast();

  const [form, setForm] = useState({
    username: "",
    email: "",
    password: "",
  });

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setForm({ ...form, [e.target.name]: e.target.value });
    setError("");
  };

  const handleSignup = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (loading) return;

    // Client-side validation
    if (form.username.trim().length < 3) {
      setError("Username must be at least 3 characters.");
      return;
    }
    if (form.password.length < 6) {
      setError("Password must be at least 6 characters.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const data = await signupUser(form);

      // Supports either an object response or a raw string token.
      const token =
        typeof data === "string" ? data : data.token;

      const refreshToken =
        typeof data === "object" && data !== null
          ? data.refresh_token
          : undefined;

      if (!token) {
        setError(
          "Your account was created, but automatic sign-in could not be completed. Please sign in."
        );

        toast({
          title: "Account created",
          description: "Please sign in to continue.",
        });

        window.location.href = "/login";
        return;
      }

      login(token, refreshToken, data.role, data.email, data.username);

      toast({
        title: "Account created!",
        description: "Welcome to TravelMate!",
      });

      window.location.href = "/";
    } catch (err: any) {
      const message =
        err?.message || "Unable to connect to the server. Please try again.";

      setError(message);

      toast({
        title: "Sign up failed",
        description: message,
        variant: "destructive",
      });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-6 py-24">
      <Card className="w-full max-w-md p-8 bg-card/95 backdrop-blur-md border border-white/20 shadow-xl animate-fade-up">
        {/* Back to role selection */}
        <Link
          to="/signup"
          className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-primary transition-colors mb-5"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to role selection
        </Link>

        <div className="flex flex-col items-center mb-6">
          <div className="h-12 w-12 rounded-full bg-primary/15 flex items-center justify-center mb-3">
            <UserPlus
              className="h-6 w-6 text-primary"
              aria-hidden="true"
            />
          </div>

          <h1 className="text-2xl font-bold">
            Create your account
          </h1>

          <p className="text-sm text-muted-foreground mt-1">
            Start planning smarter trips with AI
          </p>
        </div>

        {error && (
          <div
            role="alert"
            aria-live="polite"
            className="mb-5 flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
          >
            <AlertCircle
              className="h-5 w-5 shrink-0"
              aria-hidden="true"
            />
            <span>{error}</span>
          </div>
        )}

        <form className="space-y-4" onSubmit={handleSignup}>
          <div>
            <Label htmlFor="username">Username</Label>
            <div className="relative">
              <User className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="username"
                name="username"
                autoComplete="username"
                placeholder="Your name"
                value={form.username}
                onChange={handleChange}
                className="pl-9"
                required
                minLength={3}
              />
            </div>
          </div>

          <div>
            <Label htmlFor="email">Email</Label>
            <div className="relative">
              <Mail className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="email"
                name="email"
                type="email"
                autoComplete="email"
                placeholder="you@example.com"
                value={form.email}
                onChange={handleChange}
                className="pl-9"
                required
              />
            </div>
          </div>

          <div>
            <Label htmlFor="password">Password</Label>
            <div className="relative">
              <Lock className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
              <Input
                id="password"
                name="password"
                type="password"
                autoComplete="new-password"
                placeholder="Min. 6 characters"
                value={form.password}
                onChange={handleChange}
                className="pl-9"
                required
                minLength={6}
              />
            </div>
          </div>

          <Button
            type="submit"
            variant="hero"
            className="w-full h-11"
            disabled={loading}
          >
            {loading ? "Creating account..." : "Sign Up"}
          </Button>
        </form>

        <div className="mt-6 pt-5 border-t border-white/10 space-y-2.5 text-center text-xs text-muted-foreground">
          <p>
            Already have an account?{" "}
            <Link
              to="/login"
              className="font-medium text-foreground underline hover:text-primary transition-colors"
            >
              Sign in
            </Link>
          </p>
          <p>
            Want to register as a business partner?{" "}
            <Link
              to="/signup/partner"
              className="text-primary underline hover:opacity-80 transition-opacity"
            >
              Partner registration
            </Link>
          </p>
        </div>
      </Card>
    </div>
  );
};

export default Signup;
