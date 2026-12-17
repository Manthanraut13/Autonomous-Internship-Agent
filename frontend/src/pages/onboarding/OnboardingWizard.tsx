import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AlertCircle, Check, LogOut, RefreshCw } from 'lucide-react';
import { SkeletonCard } from '../../components/SkeletonCard';
import { useAuth } from '../../hooks/useAuth';
import {
  ApiError,
  completeOnboarding,
  getPreferences,
  getProfile,
  updateEnabledSources,
  updateOnboardingStep,
  updatePreferences,
  updateProfile,
  updateWatchlist,
} from '../../lib/api';
import type {
  DigestMode,
  Preferences,
  PreferencesUpdateRequest,
  Profile,
  ProfileUpdateRequest,
  ResumeUploadResponse,
} from '../../types/api';
import { Step1Welcome } from './Step1Welcome';
import { Step2Resume } from './Step2Resume';
import { Step3ProfileReview } from './Step3ProfileReview';
import { Step4JobInterests } from './Step4JobInterests';
import { Step5Locations } from './Step5Locations';
import { Step6SourcesWatchlist } from './Step6SourcesWatchlist';
import { Step7Filters } from './Step7Filters';
import { Step8ReviewActivate } from './Step8ReviewActivate';
import {
  WIZARD_STEPS,
  clampWizardStep,
  createDefaultPreferences,
  createDefaultProfile,
  type WizardStepNumber,
} from './wizardConstants';

function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) {
    return err.message;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

export function OnboardingWizard() {
  const { me, signOut, refreshMe } = useAuth();
  const navigate = useNavigate();

  const initializedStepRef = useRef(Boolean(me));
  const savingRef = useRef(false);
  const [currentStep, setCurrentStep] = useState<WizardStepNumber>(() =>
    clampWizardStep(me?.onboarding_step),
  );

  const [loadingInitial, setLoadingInitial] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [stepError, setStepError] = useState<string | null>(null);
  const [lastResumeLlmStructured, setLastResumeLlmStructured] = useState(false);

  const [profile, setProfile] = useState<Profile>(() =>
    createDefaultProfile(me?.id ?? ''),
  );
  const [preferences, setPreferences] = useState<Preferences>(() =>
    createDefaultPreferences(),
  );

  useEffect(() => {
    if (me && !initializedStepRef.current) {
      initializedStepRef.current = true;
      setCurrentStep(clampWizardStep(me.onboarding_step));
    }
  }, [me]);

  const hydrateWizard = useCallback(async () => {
    setLoadingInitial(true);
    setLoadError(null);
    try {
      const [loadedProfile, loadedPreferences] = await Promise.all([
        getProfile(),
        getPreferences(),
      ]);
      setProfile(loadedProfile);
      setPreferences(loadedPreferences);
    } catch (err) {
      setLoadError(
        extractErrorMessage(
          err,
          'Could not load your setup details right now. Please try again.',
        ),
      );
    } finally {
      setLoadingInitial(false);
    }
  }, []);

  useEffect(() => {
    void hydrateWizard();
  }, [hydrateWizard]);

  const hasCompletedOnboarding = (me?.onboarding_step ?? 0) >= 8;

  const advanceToStep = async (nextStep: WizardStepNumber) => {
    if (saving || savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setStepError(null);
    try {
      if (!hasCompletedOnboarding) {
        await updateOnboardingStep(Math.min(7, nextStep));
      }
      setCurrentStep(nextStep);
    } catch (err) {
      setStepError(
        extractErrorMessage(err, 'Could not save your step progress. Please try again.'),
      );
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const handleBack = () => {
    if (saving || savingRef.current) {
      return;
    }
    setStepError(null);
    setCurrentStep((prev) => (prev > 1 ? ((prev - 1) as WizardStepNumber) : 1));
  };

  const handleSkip = async () => {
    const nextStep = (currentStep < 8 ? currentStep + 1 : 8) as WizardStepNumber;
    await advanceToStep(nextStep);
  };

  const handleJumpToStep = (step: WizardStepNumber) => {
    if (saving || savingRef.current) {
      return;
    }
    setStepError(null);
    setCurrentStep(step);
  };

  const handleResumeUploaded = (result: ResumeUploadResponse) => {
    setStepError(null);
    setLastResumeLlmStructured(Boolean(result.llm_structured));
    setProfile(result);
  };

  const handleSaveProfileAndNext = async (payload: ProfileUpdateRequest) => {
    if (saving || savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setStepError(null);
    try {
      const updated = await updateProfile(payload);
      setProfile(updated);
      if (!hasCompletedOnboarding) {
        await updateOnboardingStep(4);
      }
      setCurrentStep(4);
    } catch (err) {
      setStepError(
        extractErrorMessage(err, 'Could not save your profile changes. Please try again.'),
      );
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const handleSavePreferencesAndNext = async (
    patch: PreferencesUpdateRequest,
    nextStep: WizardStepNumber,
  ) => {
    if (saving || savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setStepError(null);
    try {
      const updated = await updatePreferences(patch);
      setPreferences(updated);
      if (!hasCompletedOnboarding) {
        await updateOnboardingStep(Math.min(7, nextStep));
      }
      setCurrentStep(nextStep);
    } catch (err) {
      setStepError(
        extractErrorMessage(err, 'Could not save your preferences. Please try again.'),
      );
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const handleSaveSourcesAndWatchlist = async (patch: {
    enabled_sources: string[];
    watchlist_company_ids: string[];
    muted_company_ids: string[];
  }) => {
    if (saving || savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setStepError(null);
    try {
      const [sourcesRes, watchlistRes] = await Promise.all([
        updateEnabledSources(patch.enabled_sources),
        updateWatchlist({
          watchlist_company_ids: patch.watchlist_company_ids,
          muted_company_ids: patch.muted_company_ids,
        }),
      ]);
      setPreferences((prev) => ({
        ...prev,
        enabled_sources: sourcesRes.enabled_sources,
        watchlist_company_ids: watchlistRes.watchlist_company_ids,
        muted_company_ids: watchlistRes.muted_company_ids,
      }));
      if (!hasCompletedOnboarding) {
        await updateOnboardingStep(7);
      }
      setCurrentStep(7);
    } catch (err) {
      setStepError(
        extractErrorMessage(
          err,
          'Could not save your sources and company watchlist. Please try again.',
        ),
      );
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const handleActivate = async (digestMode: DigestMode) => {
    if (saving || savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setStepError(null);
    try {
      const updatedPrefs = await updatePreferences({ digest_mode: digestMode });
      setPreferences(updatedPrefs);
      await completeOnboarding(true);
      await refreshMe();
      navigate('/matches', { replace: true });
    } catch (err) {
      setStepError(
        extractErrorMessage(err, 'Could not activate your agent right now. Please try again.'),
      );
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const progressPercent = Math.round((currentStep / 8) * 100);

  return (
    <div className="min-h-screen bg-[#eef2f7] py-6 sm:py-10 px-4 text-[#0f1c2b]">
      <div className="max-w-3xl mx-auto space-y-5">
        <header className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-4 sm:p-5 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-[#136299] text-[#ffffff] flex items-center justify-center font-bold text-[14px] tracking-tight shrink-0">
                IA
              </div>
              <div>
                <h1 className="text-[16px] font-bold text-[#0f1c2b] leading-tight">
                  Agent Setup Wizard
                </h1>
                <p className="text-[12px] text-[#4a6080]">
                  {me?.email ?? 'Personalize your internship matches'}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <span className="font-mono text-[12px] font-bold text-[#136299] bg-[#e4efff] px-2.5 py-1 rounded-full">
                Step {currentStep} of 8
              </span>
              <Link
                to="/privacy"
                className="text-[12px] font-semibold text-[#4a6080] hover:text-[#136299]"
              >
                Privacy
              </Link>
              <button
                type="button"
                onClick={() => {
                  void signOut();
                }}
                className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#4a6080] hover:text-[#ba1a1a] cursor-pointer"
              >
                <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
                Sign out
              </button>
            </div>
          </div>

          <div
            role="progressbar"
            aria-label="Onboarding progress"
            aria-valuenow={currentStep}
            aria-valuemin={1}
            aria-valuemax={8}
            className="w-full h-2 rounded-full bg-[#e4efff] overflow-hidden"
          >
            <div
              className="h-full bg-[#136299] transition-all duration-300"
              style={{ width: `${progressPercent}%` }}
            />
          </div>

          <nav aria-label="Onboarding steps" className="grid grid-cols-4 sm:grid-cols-8 gap-1.5">
            {WIZARD_STEPS.map((item) => {
              const isCurrent = item.step === currentStep;
              const isDone = item.step < currentStep;
              return (
                <button
                  key={item.step}
                  type="button"
                  disabled={saving || loadingInitial}
                  onClick={() => handleJumpToStep(item.step)}
                  aria-current={isCurrent ? 'step' : undefined}
                  className={`flex items-center justify-center gap-1 px-2 py-1.5 rounded-lg text-[11px] font-semibold border transition-colors cursor-pointer disabled:cursor-not-allowed ${
                    isCurrent
                      ? 'bg-[#136299] border-[#136299] text-[#ffffff]'
                      : isDone
                        ? 'bg-[#eef4ff] border-[#c5d7ee] text-[#136299] hover:border-[#136299]'
                        : 'bg-[#f8f9ff] border-[#d4dde8] text-[#4a6080] hover:border-[#5b9bd5]'
                  }`}
                >
                  {isDone ? (
                    <Check className="w-3 h-3 shrink-0" aria-hidden="true" />
                  ) : (
                    <span className="font-mono">{item.step}</span>
                  )}
                  <span className="hidden md:inline truncate">{item.shortLabel}</span>
                </button>
              );
            })}
          </nav>
        </header>

        {loadingInitial ? (
          <SkeletonCard variant="panel" count={2} />
        ) : loadError ? (
          <div
            role="alert"
            className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 sm:p-8 text-center shadow-sm space-y-4"
          >
            <div className="inline-flex items-center justify-center w-11 h-11 rounded-full bg-[#ffdad6] text-[#ba1a1a]">
              <AlertCircle className="w-5 h-5" aria-hidden="true" />
            </div>
            <h2 className="text-[18px] font-bold text-[#0f1c2b]">Could not load setup</h2>
            <p className="text-[13px] text-[#4a6080]">{loadError}</p>
            <div className="flex justify-center gap-3">
              <button
                type="button"
                onClick={() => {
                  void hydrateWizard();
                }}
                className="btn-primary"
              >
                <RefreshCw className="w-4 h-4" aria-hidden="true" />
                Try again
              </button>
              <button
                type="button"
                onClick={() => {
                  void signOut();
                }}
                className="btn-secondary"
              >
                Sign out
              </button>
            </div>
          </div>
        ) : (
          <main className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 sm:p-8 shadow-sm space-y-5">
            {stepError && (
              <div
                role="alert"
                className="flex items-start gap-2.5 bg-[#ffdad6]/60 border border-[#ba1a1a]/30 text-[#93000a] rounded-xl p-3.5 text-[13px]"
              >
                <AlertCircle
                  className="w-4 h-4 shrink-0 mt-0.5 text-[#ba1a1a]"
                  aria-hidden="true"
                />
                <span>{stepError}</span>
              </div>
            )}

            {currentStep === 1 && (
              <Step1Welcome
                name={me?.name ?? null}
                email={me?.email ?? ''}
                saving={saving}
                onNext={() => advanceToStep(2)}
                onSkip={handleSkip}
              />
            )}

            {currentStep === 2 && (
              <Step2Resume
                profile={profile}
                saving={saving}
                initialLlmStructured={lastResumeLlmStructured}
                onUploaded={handleResumeUploaded}
                onNext={() => advanceToStep(3)}
                onBack={handleBack}
                onSkip={handleSkip}
              />
            )}

            {currentStep === 3 && (
              <Step3ProfileReview
                profile={profile}
                saving={saving}
                onSaveAndNext={handleSaveProfileAndNext}
                onBack={handleBack}
                onSkip={handleSkip}
              />
            )}

            {currentStep === 4 && (
              <Step4JobInterests
                preferences={preferences}
                saving={saving}
                onSaveAndNext={(patch) => handleSavePreferencesAndNext(patch, 5)}
                onBack={handleBack}
                onSkip={handleSkip}
              />
            )}

            {currentStep === 5 && (
              <Step5Locations
                preferences={preferences}
                saving={saving}
                onSaveAndNext={(patch) => handleSavePreferencesAndNext(patch, 6)}
                onBack={handleBack}
                onSkip={handleSkip}
              />
            )}

            {currentStep === 6 && (
              <Step6SourcesWatchlist
                initialEnabledSources={preferences.enabled_sources}
                initialWatchlistIds={preferences.watchlist_company_ids}
                initialMutedIds={preferences.muted_company_ids}
                saving={saving}
                onSaveAndNext={handleSaveSourcesAndWatchlist}
                onBack={handleBack}
                onSkip={handleSkip}
              />
            )}

            {currentStep === 7 && (
              <Step7Filters
                preferences={preferences}
                saving={saving}
                onSaveAndNext={(patch) => handleSavePreferencesAndNext(patch, 8)}
                onBack={handleBack}
                onSkip={handleSkip}
              />
            )}

            {currentStep === 8 && (
              <Step8ReviewActivate
                profile={profile}
                preferences={preferences}
                saving={saving}
                onActivate={handleActivate}
                onBack={handleBack}
                onJumpToStep={handleJumpToStep}
              />
            )}
          </main>
        )}
      </div>
    </div>
  );
}
