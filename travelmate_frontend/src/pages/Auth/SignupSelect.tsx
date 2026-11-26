import { Link } from "react-router-dom";
import { Card } from "@/components/ui/card";
import { MapPin, Building2, ArrowRight } from "lucide-react";

const SignupSelect = () => {
  return (
    <div className="min-h-screen flex items-center justify-center px-6 py-24">
      <div className="w-full max-w-2xl animate-fade-up">
        <div className="text-center mb-10">
          <h1 className="text-3xl font-bold tracking-tight">
            Join TravelMate
          </h1>
          <p className="text-muted-foreground mt-2">
            Choose how you'd like to get started
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-6">
          {/* Traveler option */}
          <Link to="/signup/traveler" className="group">
            <Card className="h-full p-6 bg-card/95 backdrop-blur-md border border-white/20 shadow-lg hover:shadow-xl hover:border-primary/40 transition-all duration-200 cursor-pointer">
              <div className="flex flex-col items-center text-center gap-4">
                <div className="h-14 w-14 rounded-full bg-primary/15 flex items-center justify-center group-hover:bg-primary/25 transition-colors">
                  <MapPin className="h-7 w-7 text-primary" />
                </div>
                <div>
                  <h2 className="text-xl font-semibold">I'm a Traveler</h2>
                  <p className="text-sm text-muted-foreground mt-2 leading-relaxed">
                    Discover destinations, get AI-powered recommendations, plan trips, and book accommodations.
                  </p>
                </div>
                <div className="flex items-center gap-1.5 text-sm font-medium text-primary group-hover:gap-2.5 transition-all mt-2">
                  Create Traveler Account
                  <ArrowRight className="h-4 w-4" />
                </div>
              </div>
            </Card>
          </Link>

          {/* Partner option */}
          <Link to="/signup/partner" className="group">
            <Card className="h-full p-6 bg-card/95 backdrop-blur-md border border-white/20 shadow-lg hover:shadow-xl hover:border-amber-500/40 transition-all duration-200 cursor-pointer">
              <div className="flex flex-col items-center text-center gap-4">
                <div className="h-14 w-14 rounded-full bg-amber-500/15 flex items-center justify-center group-hover:bg-amber-500/25 transition-colors">
                  <Building2 className="h-7 w-7 text-amber-600 dark:text-amber-400" />
                </div>
                <div>
                  <h2 className="text-xl font-semibold">I'm a Travel Partner</h2>
                  <p className="text-sm text-muted-foreground mt-2 leading-relaxed">
                    List your hotel, resort, homestay, or tour services. Manage bookings and grow your business.
                  </p>
                </div>
                <div className="flex items-center gap-1.5 text-sm font-medium text-amber-600 dark:text-amber-400 group-hover:gap-2.5 transition-all mt-2">
                  Register Your Business
                  <ArrowRight className="h-4 w-4" />
                </div>
              </div>
            </Card>
          </Link>
        </div>

        <p className="text-center mt-8 text-sm text-muted-foreground">
          Already have an account?{" "}
          <Link
            to="/login"
            className="font-medium text-foreground underline hover:text-primary transition-colors"
          >
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
};

export default SignupSelect;
