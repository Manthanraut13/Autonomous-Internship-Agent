import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import type { AuthChangeEvent, Session } from '@supabase/supabase-js';
import { ApiError, getMe } from '../lib/api';
import { isSupabaseConfigured, supabase } from '../lib/supabase';
import type { MeResponse } from '../types/api';
import { AuthContext, type AuthContextValue } from './authContextValue';

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [me, setMe] = useState<MeResponse | null>(null);
  const meRef = useRef<MeResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(isSupabaseConfigured);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    meRef.current = me;
  }, [me]);

  const loadMe = useCallback(async (activeSession: Session | null): Promise<MeResponse | null> => {
    if (!activeSession) {
      setMe(null);
      setError(null);
      return null;
    }

    try {
      const profile = await getMe();
      setMe(profile);
      setError(null);
      return profile;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setSession(null);
        setMe(null);
        setError(null);
        if (supabase) {
          await supabase.auth.signOut({ scope: 'local' }).catch(() => undefined);
        }
        return null;
      }
      setMe(null);
      setError('Could not reach the server to verify your account. Please try again.');
      return null;
    }
  }, []);

  const refreshMe = useCallback(async (): Promise<MeResponse | null> => {
    if (!supabase) {
      setMe(null);
      setError(null);
      return null;
    }
    setLoading(true);
    try {
      const { data } = await supabase.auth.getSession();
      const nextSession = data.session ?? null;
      setSession(nextSession);
      return await loadMe(nextSession);
    } finally {
      setLoading(false);
    }
  }, [loadMe]);

  useEffect(() => {
    const client = supabase;
    if (!client) {
      setLoading(false);
      return;
    }

    let active = true;

    const init = async () => {
      try {
        const { data } = await client.auth.getSession();
        if (!active) {
          return;
        }
        const initialSession = data.session ?? null;
        setSession(initialSession);
        await loadMe(initialSession);
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    void init();

    const {
      data: { subscription },
    } = client.auth.onAuthStateChange(
      (event: AuthChangeEvent, nextSession: Session | null) => {
        if (!active) {
          return;
        }
        // init() already handles the initial session load
        if (event === 'INITIAL_SESSION') {
          return;
        }
        setSession(nextSession);
        if (!nextSession) {
          setMe(null);
          setError(null);
          setLoading(false);
          return;
        }
        // Do not unmount the dashboard with a full-screen spinner on token refresh / tab refocus
        const sameLoadedUser =
          meRef.current !== null && meRef.current.id === nextSession.user?.id;
        if (!sameLoadedUser) {
          setLoading(true);
        }
        void loadMe(nextSession).finally(() => {
          if (active) {
            setLoading(false);
          }
        });
      },
    );

    return () => {
      active = false;
      subscription.unsubscribe();
    };
  }, [loadMe]);

  const signInWithGoogle = useCallback(async () => {
    if (!supabase) {
      throw new Error('Sign-in is not configured in this environment.');
    }
    const redirectTo = `${window.location.origin}/matches`;
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: { redirectTo },
    });
    if (oauthError) {
      throw new Error(oauthError.message || 'Unable to start Google sign-in.');
    }
  }, []);

  const signOut = useCallback(async () => {
    try {
      if (supabase) {
        await supabase.auth.signOut();
      }
    } finally {
      setSession(null);
      setMe(null);
      setError(null);
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      session,
      me,
      loading,
      error,
      isConfigured: isSupabaseConfigured,
      signInWithGoogle,
      signOut,
      refreshMe,
    }),
    [session, me, loading, error, signInWithGoogle, signOut, refreshMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
