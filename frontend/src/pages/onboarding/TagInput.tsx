import { useState, type KeyboardEvent } from 'react';
import { Plus, X } from 'lucide-react';
import { dedupeStrings } from './wizardConstants';

export interface TagInputProps {
  id: string;
  label: string;
  value: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  helperText?: string;
  suggestions?: readonly string[];
  maxItems?: number;
  maxLength?: number;
  disabled?: boolean;
  addButtonLabel?: string;
}

export function TagInput({
  id,
  label,
  value,
  onChange,
  placeholder = 'Type an item and press Enter',
  helperText,
  suggestions,
  maxItems = 50,
  maxLength = 80,
  disabled = false,
  addButtonLabel = 'Add',
}: TagInputProps) {
  const [draft, setDraft] = useState('');

  const addItem = (raw: string) => {
    if (disabled) {
      return;
    }
    const trimmed = raw.trim().slice(0, maxLength);
    if (!trimmed) {
      return;
    }
    if (value.length >= maxItems) {
      return;
    }
    const next = dedupeStrings([...value, trimmed]);
    onChange(next);
    setDraft('');
  };

  const removeItem = (target: string) => {
    if (disabled) {
      return;
    }
    const lowerTarget = target.toLowerCase();
    onChange(value.filter((item) => item.toLowerCase() !== lowerTarget));
  };

  const toggleSuggestion = (suggestion: string) => {
    if (disabled) {
      return;
    }
    const exists = value.some((item) => item.toLowerCase() === suggestion.toLowerCase());
    if (exists) {
      removeItem(suggestion);
    } else if (value.length < maxItems) {
      onChange(dedupeStrings([...value, suggestion]));
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      addItem(draft);
    }
  };

  return (
    <div className="space-y-2.5">
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="block text-[13px] font-bold text-[#0f1c2b]">
          {label}
        </label>
        <span className="font-mono text-[11px] text-[#7a95b0]">
          {value.length}/{maxItems}
        </span>
      </div>

      {helperText && <p className="text-[12px] text-[#4a6080]">{helperText}</p>}

      <div className="flex gap-2">
        <input
          id={id}
          type="text"
          value={draft}
          maxLength={maxLength}
          disabled={disabled || value.length >= maxItems}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={placeholder}
          className="flex-1 px-3 py-2 rounded-lg bg-[#f8f9ff] border border-[#d4dde8] text-[13px] text-[#0f1c2b] placeholder:text-[#7a95b0] focus:outline-none focus:border-[#136299] focus:bg-[#ffffff]"
        />
        <button
          type="button"
          disabled={disabled || !draft.trim() || value.length >= maxItems}
          onClick={() => addItem(draft)}
          className="btn-secondary shrink-0 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          <Plus className="w-3.5 h-3.5" aria-hidden="true" />
          {addButtonLabel}
        </button>
      </div>

      {value.length > 0 && (
        <div className="flex flex-wrap gap-1.5 pt-1" role="list" aria-label={`${label} selected`}>
          {value.map((item) => (
            <span
              key={item}
              role="listitem"
              className="tag-badge bg-[#eef4ff] border-[#c5d7ee] text-[#0f1c2b] py-1 px-2.5 text-[12px]"
            >
              <span>{item}</span>
              <button
                type="button"
                disabled={disabled}
                onClick={() => removeItem(item)}
                aria-label={`Remove ${item}`}
                className="inline-flex items-center justify-center rounded-full p-0.5 text-[#4a6080] hover:text-[#ba1a1a] hover:bg-[#ffdad6]/50 transition-colors cursor-pointer"
              >
                <X className="w-3 h-3" aria-hidden="true" />
              </button>
            </span>
          ))}
        </div>
      )}

      {suggestions && suggestions.length > 0 && (
        <div className="space-y-1.5 pt-1">
          <p className="text-[11px] font-semibold text-[#4a6080]">Quick suggestions</p>
          <div className="flex flex-wrap gap-1.5">
            {suggestions.map((suggestion) => {
              const selected = value.some(
                (item) => item.toLowerCase() === suggestion.toLowerCase(),
              );
              return (
                <button
                  key={suggestion}
                  type="button"
                  disabled={disabled}
                  aria-pressed={selected}
                  onClick={() => toggleSuggestion(suggestion)}
                  className={`px-2.5 py-1 rounded-full text-[11.5px] font-semibold border transition-colors cursor-pointer ${
                    selected
                      ? 'bg-[#136299] border-[#136299] text-[#ffffff]'
                      : 'bg-[#f4f7fb] border-[#d4dde8] text-[#4a6080] hover:border-[#5b9bd5] hover:text-[#0f1c2b]'
                  }`}
                >
                  {selected ? `✓ ${suggestion}` : `+ ${suggestion}`}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
