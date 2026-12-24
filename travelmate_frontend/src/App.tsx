import { useContext } from "react";
import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";

import Index from "./pages/Index";
import NotFound from "./pages/NotFound";
import DestinationPage from "./pages/DestinationPage";
import Login from "./pages/Auth/Login";
import Signup from "./pages/Auth/Signup";
import SignupSelect from "./pages/Auth/SignupSelect";
import PartnerSignup from "./pages/Auth/PartnerSignup";
import ForgotPassword from "./pages/Auth/ForgotPassword";
import ResetPassword from "./pages/Auth/ResetPassword";
import Favorites from "./pages/Favorites";
import SavedTrips from "./pages/SavedTrips";
import Chatbot from "./pages/Chatbot";
import HotelDetails from "./pages/HotelDetails";
import PackageDetails from "./pages/PackageDetails";
import BookingFlow from "./pages/BookingFlow";
import BookingConfirmation from "./pages/BookingConfirmation";
import PartnerRegister from "./pages/Partner/PartnerRegister";
import PartnerDashboard from "./pages/Partner/PartnerDashboard";
import RequireAuth from "./hooks/RequireAuth";
import { AuthContext } from "./hooks/AuthContext";
import { PageTransition } from "@/components/PageTransition";

const queryClient = new QueryClient();

const HomeRoute = () => {
  const { token, role } = useContext(AuthContext);

  if (!token) {
    return <Navigate to="/signup" replace />;
  }

  if (role === "partner") {
    return <Navigate to="/partner/dashboard" replace />;
  }

  return <PageTransition><Index /></PageTransition>;
};

const App = () => (
  <QueryClientProvider client={queryClient}>
    <TooltipProvider>
      <Toaster />
      <Sonner />
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<HomeRoute />} />

          {/* Destination Details Page */}
          <Route path="/destination/:id" element={<PageTransition><DestinationPage /></PageTransition>} />

          {/* Auth */}
          <Route path="/login" element={<PageTransition><Login /></PageTransition>} />
          <Route path="/partner/login" element={<PageTransition><Login isPartner={true} /></PageTransition>} />
          <Route path="/signup" element={<PageTransition><SignupSelect /></PageTransition>} />
          <Route path="/signup/traveler" element={<PageTransition><Signup /></PageTransition>} />
          <Route path="/signup/partner" element={<PageTransition><PartnerSignup /></PageTransition>} />
          <Route path="/forgot-password" element={<PageTransition><ForgotPassword /></PageTransition>} />
          <Route path="/reset-password" element={<PageTransition><ResetPassword /></PageTransition>} />

          {/* Hotel Details */}
          <Route path="/hotel/:id" element={<PageTransition><HotelDetails /></PageTransition>} />
          <Route path="/package/:id" element={<PageTransition><PackageDetails /></PageTransition>} />

          {/* Hotel Booking */}
          <Route path="/booking/:hotelId" element={<PageTransition><BookingFlow /></PageTransition>} />
          <Route path="/booking-confirmation/:reference" element={<PageTransition><BookingConfirmation /></PageTransition>} />

          {/* Partner Portal (requires auth + partner role) */}
          <Route path="/partner/register" element={<PageTransition><PartnerRegister /></PageTransition>} />
          <Route
            path="/partner/dashboard"
            element={
              <RequireAuth allowedRoles={["partner"]}>
                <PageTransition><PartnerDashboard /></PageTransition>
              </RequireAuth>
            }
          />

          {/* Favorites */}
          <Route path="/favorites" element={<PageTransition><Favorites /></PageTransition>} />

          {/* Saved Trips */}
          <Route path="/saved-trips" element={<PageTransition><SavedTrips /></PageTransition>} />

          {/* AI Chat */}
          <Route path="/chat" element={<PageTransition><Chatbot /></PageTransition>} />

          {/* Catch all */}
          <Route path="*" element={<PageTransition><NotFound /></PageTransition>} />
        </Routes>
      </BrowserRouter>
    </TooltipProvider>
  </QueryClientProvider>
);

export default App;
