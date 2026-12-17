import { createContext } from 'react';
import type { Session } from '@supabase/supabase-js';
import type { MeResponse } from '../types/api';

export interface AuthContextValue {
  session: Session | null;
  me: MeResponse | null;
  loading: boolean;
  error: string | null;
  isConfigured: boolean;
  signInWithGoogle: () => Promise<void>;
  signOut: () => Promise<void>;
  refreshMe: () => Promise<MeResponse | null>;
}

export const AuthContext = createContext<AuthContextValue | null>(null);
