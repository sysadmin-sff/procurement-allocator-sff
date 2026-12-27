import { PaymentsPage } from './routes/gantt/PaymentsPage';
import { HistoryPage } from './routes/gantt/HistoryPage';
import { Installation } from './routes/installation/Installation';
import { Route, Routes } from 'react-router-dom';
import { AppLayout } from './layout/AppLayout';
import { ModuleRoute } from './auth/ModuleRoute';
import { RequireAuth } from './auth/RequireAuth';
import {
  AllocationResultPage,
  CategoriesPage,
  LoginPage,
  MaterialsPage,
  GanttPage,
  GanttProblemsPage,
  GanttSettingsPage,
  MeasurementsPage,
  MeasurementVisitsPage,
  OrderDetailPage,
  PriceComparisonPage,
  PriceListImportReviewPage,
  PriceDynamicsPage,
  PriceMatrixPage,
  ProjectBuilderPage,
  ProjectRouterPage,
  ProjectsListPage,
  PmPage,
  ProjectTemplatesPage,
  PurchaseRecordsPage,
  SupplierDetailPage,
  SuppliersPage,
  UsersPage,
} from './routes';

function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route path="/" element={<ModuleRoute />} />
        <Route element={<ModuleRoute section="procurement" />}>
          <Route path="/projects" element={<ProjectsListPage />} />
          <Route path="/projects/new" element={<ProjectBuilderPage />} />
          <Route path="/projects/:projectId" element={<ProjectRouterPage />} />
          <Route path="/projects/:projectId/allocation" element={<AllocationResultPage />} />
          <Route path="/projects/:projectId/purchases" element={<PurchaseRecordsPage />} />
          <Route path="/projects/:projectId/comparison" element={<PriceComparisonPage />} />
          <Route path="/orders/:orderId" element={<OrderDetailPage />} />
          <Route path="/price-list-imports/:importId" element={<PriceListImportReviewPage />} />
          <Route path="/prices" element={<PriceMatrixPage />} />
          <Route path="/prices/dynamics" element={<PriceDynamicsPage />} />
          <Route path="/materials" element={<MaterialsPage />} />
          <Route path="/categories" element={<CategoriesPage />} />
          <Route path="/suppliers" element={<SuppliersPage />} />
          <Route path="/suppliers/:supplierId" element={<SupplierDetailPage />} />
          <Route path="/project-templates" element={<ProjectTemplatesPage />} />
        </Route>
        <Route element={<ModuleRoute section="users" />}>
          <Route path="/users" element={<UsersPage />} />
        </Route>
        <Route element={<ModuleRoute section="measurements" />}>
          <Route path="/measurements" element={<MeasurementsPage />} />
          <Route path="/measurements/visits" element={<MeasurementVisitsPage />} />
        </Route>
        <Route element={<ModuleRoute section="installation" />}>
          <Route path="/installation/:view?" element={<Installation />} />
        </Route>
        <Route element={<ModuleRoute section="gantt" />}>
          <Route path="/gantt" element={<GanttPage />} />
          <Route path="/gantt/payments" element={<PaymentsPage />} />
          <Route path="/gantt/history" element={<HistoryPage />} />
          <Route path="/gantt/problems" element={<GanttProblemsPage />} />
          <Route path="/gantt/crews" element={<GanttSettingsPage key="crews" crewsOnly />} />
          <Route path="/gantt/settings" element={<GanttSettingsPage />} />
        </Route>
        <Route element={<ModuleRoute section="pm" />}>
          <Route path="/pm" element={<PmPage />} />
        </Route>
      </Route>
    </Routes>
  );
}

export default App;
