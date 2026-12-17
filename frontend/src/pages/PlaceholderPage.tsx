import { Link } from 'react-router-dom';
import { ArrowRight, Clock, SlidersHorizontal } from 'lucide-react';

export interface PlaceholderAction {
  label: string;
  to: string;
  primary?: boolean;
}

export interface PlaceholderPageProps {
  title: string;
  phase: string;
  description: string;
  actions?: readonly PlaceholderAction[];
}

export function PlaceholderPage({
  title,
  phase,
  description,
  actions,
}: PlaceholderPageProps) {
  const resolvedActions: readonly PlaceholderAction[] =
    actions && actions.length > 0
      ? actions
      : [
          { label: 'Back to Matches', to: '/matches', primary: true },
          { label: 'Edit Preferences', to: '/preferences' },
        ];

  return (
    <div className="max-w-2xl mx-auto py-4">
      <section className="bg-[#ffffff] border border-[#d4dde8] rounded-2xl p-6 sm:p-8 shadow-sm space-y-5">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#e4efff] text-[#136299] text-[12px] font-bold">
          <Clock className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Planned for {phase}</span>
        </div>

        <header className="space-y-2">
          <h1 className="text-[22px] font-bold text-[#0f1c2b] tracking-tight">{title}</h1>
          <p className="text-[13.5px] text-[#4a6080] leading-relaxed">{description}</p>
        </header>

        <div className="bg-[#f4f7fb] border border-[#d4dde8] rounded-xl p-4 text-[12.5px] text-[#41474f] leading-relaxed">
          In the meantime, your active job sources can be toggled in{' '}
          <Link to="/preferences" className="font-semibold text-[#136299] hover:underline">
            Preferences
          </Link>
          , and your matched roles and application statuses are ready in{' '}
          <Link to="/matches" className="font-semibold text-[#136299] hover:underline">
            Matches
          </Link>
          .
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-2">
          {resolvedActions.map((action) => (
            <Link
              key={`${action.to}-${action.label}`}
              to={action.to}
              className={`${action.primary ? 'btn-primary' : 'btn-secondary'} no-underline`}
            >
              {action.primary ? (
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              ) : (
                <SlidersHorizontal className="w-4 h-4" aria-hidden="true" />
              )}
              <span>{action.label}</span>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
