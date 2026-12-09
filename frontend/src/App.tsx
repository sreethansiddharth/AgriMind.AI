import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AppLayout, MobileMenu, RequireAuth } from "./components/Layout";
import Account from "./pages/Account";
import Admin from "./pages/admin/Admin";
import { DevMailbox, ForgotPassword, Landing, LegalPage, Login, Register, ResetPassword, VerifyEmail } from "./pages/AuthPages";
// import Billing from "./pages/Billing"; // Plan and billing commented out for now
import CropRecommendation from "./pages/CropRecommendation";
import Dashboard from "./pages/Dashboard";
import Directory from "./pages/Directory";
import SoilTest from "./pages/SoilTest";
import ExpertWorkspace from "./pages/Expert";
import FarmDetail from "./pages/FarmDetail";
import Market from "./pages/Market";
import Shop from "./pages/Shop";
import Farms from "./pages/Farms";
import { Notifications, Support, TicketView } from "./pages/Misc";
import Organisations, { OrgDetail } from "./pages/Organisations";
import { CaseDetail, CaseList, NewCase } from "./pages/PlantDoctor";

/** The groundwater check now lives in the Crop Advisor; old links (and notifications) keep working, with the farm they named. */
function ToCropAdvisor() {
  const { search } = useLocation();
  return <Navigate to={`/crop-recommendation${search}`} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/dev-mailbox" element={<DevMailbox />} />
      <Route path="/terms" element={<LegalPage kind="terms" />} />
      <Route path="/privacy" element={<LegalPage kind="privacy" />} />
      <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/farms" element={<Farms />} />
        <Route path="/farms/:farmId" element={<FarmDetail />} />
        <Route path="/crop-recommendation" element={<CropRecommendation />} />
        <Route path="/groundwater" element={<ToCropAdvisor />} />
        <Route path="/soil-test" element={<SoilTest />} />
        <Route path="/cases" element={<CaseList />} />
        <Route path="/cases/new" element={<NewCase />} />
        <Route path="/cases/:caseId" element={<CaseDetail />} />
        <Route path="/market" element={<Market />} />
        <Route path="/shop" element={<Shop />} />
        <Route path="/directory" element={<Directory />} />
        <Route path="/expert" element={<ExpertWorkspace />} />
        <Route path="/expert/cases/:caseId" element={<CaseDetail expertView />} />
        <Route path="/organisations" element={<Organisations />} />
        <Route path="/organisations/:orgId" element={<OrgDetail />} />
        {/* <Route path="/billing" element={<Billing />} /> */}
        <Route path="/notifications" element={<Notifications />} />
        <Route path="/support" element={<Support />} />
        <Route path="/support/:ticketId" element={<TicketView />} />
        <Route path="/account" element={<Account />} />
        <Route path="/menu" element={<MobileMenu />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="/admin/tickets/:ticketId" element={<TicketView staff />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
