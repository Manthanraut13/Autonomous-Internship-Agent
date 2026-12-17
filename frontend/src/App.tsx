import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AdminRoute } from './components/AdminRoute';
import { Layout } from './components/Layout';
import { ProtectedRoute } from './components/ProtectedRoute';
import { AuthProvider } from './context/AuthContext';
import { AccountPage } from './pages/AccountPage';
import { LoginPage } from './pages/LoginPage';
import { MatchesInboxPage } from './pages/MatchesInboxPage';
import { OnboardingWizard } from './pages/onboarding/OnboardingWizard';
import { PlaceholderPage } from './pages/PlaceholderPage';
import { PreferencesPage } from './pages/PreferencesPage';
import { PrivacyPage } from './pages/PrivacyPage';
import { ProfilePage } from './pages/ProfilePage';
import { TrackerPage } from './pages/TrackerPage';
import './App.css';

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/privacy" element={<PrivacyPage />} />

          <Route element={<ProtectedRoute requireOnboardingComplete={false} />}>
            <Route path="/onboarding" element={<OnboardingWizard />} />
          </Route>

          <Route element={<ProtectedRoute />}>
            <Route element={<Layout />}>
              <Route path="/matches" element={<MatchesInboxPage />} />
              <Route path="/matches/:id" element={<MatchesInboxPage />} />
              <Route path="/tracker" element={<TrackerPage />} />
              <Route path="/preferences" element={<PreferencesPage />} />
              <Route path="/profile" element={<ProfilePage />} />
              <Route path="/account" element={<AccountPage />} />
              <Route
                path="/sources"
                element={
                  <PlaceholderPage
                    title="Sources & Companies"
                    phase="Phase 4 & Phase 5"
                    description="Browse verified company career pages, manage your company watchlist or muted list, and suggest new companies to track."
                  />
                }
              />
              <Route
                path="/usage"
                element={
                  <PlaceholderPage
                    title="Usage & Quota"
                    phase="Phase 5"
                    description="View your daily AI match review allocation, token usage history, and bring-your-own Groq API key settings."
                  />
                }
              />
              <Route element={<AdminRoute />}>
                <Route
                  path="/admin"
                  element={
                    <PlaceholderPage
                      title="Admin Console"
                      phase="Phase 6"
                      description="Manage invite codes, user accounts, source health, company verification queue, and scheduled worker runs."
                    />
                  }
                />
                <Route
                  path="/admin/*"
                  element={
                    <PlaceholderPage
                      title="Admin Console"
                      phase="Phase 6"
                      description="Manage invite codes, user accounts, source health, company verification queue, and scheduled worker runs."
                    />
                  }
                />
              </Route>
            </Route>
          </Route>

          <Route path="/" element={<Navigate to="/matches" replace />} />
          <Route path="*" element={<Navigate to="/matches" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
