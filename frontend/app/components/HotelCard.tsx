'use client';

/** A hotel recommended by the AI. No live prices yet: those are on the booking site. */
export interface Hotel {
  id: string;
  name: string;
  /** Why the AI picked it for this request. */
  why: string;
  /** "Shinjuku, Tokyo, Japan" */
  location: string;
  /** 1 budget .. 4 luxury */
  priceLevel?: number;
  highlights: string[];
  /** Stay22 affiliate link (Allez). */
  bookingUrl?: string;
}

const PRICE_LABELS = ['Budget', 'Mid-range', 'Upscale', 'Luxury'];

function PriceLevel({ level }: { level: number }) {
  const label = PRICE_LABELS[level - 1];
  return (
    <span
      className="flex-shrink-0 inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium"
      style={{ border: '1px solid var(--card-border)', color: 'var(--card-text-secondary)' }}
      title={`${label} (typical nightly rate)`}
    >
      <span aria-hidden="true" className="font-semibold tracking-tight">
        <span style={{ color: 'var(--card-text)' }}>{'$'.repeat(level)}</span>
        <span className="opacity-40">{'$'.repeat(4 - level)}</span>
      </span>
      {label}
    </span>
  );
}

export default function HotelCard({ hotel }: { hotel: Hotel }) {
  return (
    <div
      className="rounded-lg shadow-lg transition-all hover:shadow-xl flex flex-col h-full p-6"
      style={{
        backgroundColor: 'var(--card-bg)',
        border: '1px solid var(--card-border)',
      }}
    >
      <div className="flex items-start justify-between gap-3 mb-2">
        <h3 className="text-xl font-bold line-clamp-2 min-w-0" style={{ color: 'var(--card-text)' }}>
          {hotel.bookingUrl ? (
            <a
              href={hotel.bookingUrl}
              target="_blank"
              rel="sponsored noopener noreferrer"
              className="hover:underline"
            >
              {hotel.name}
            </a>
          ) : (
            hotel.name
          )}
        </h3>
        {hotel.priceLevel && <PriceLevel level={hotel.priceLevel} />}
      </div>

      {hotel.location && (
        <p className="flex items-start gap-1.5 text-sm mb-4" style={{ color: 'var(--card-text-secondary)' }}>
          <svg className="w-4 h-4 mt-0.5 flex-shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M17.657 16.657L13.414 20.9a2 2 0 01-2.828 0l-4.243-4.243a8 8 0 1111.314 0z" />
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 11a3 3 0 11-6 0 3 3 0 016 0z" />
          </svg>
          <span>{hotel.location}</span>
        </p>
      )}

      {hotel.why && (
        <p className="text-sm leading-relaxed mb-4" style={{ color: 'var(--card-text)' }}>
          {hotel.why}
        </p>
      )}

      {hotel.highlights.length > 0 && (
        <ul className="flex flex-wrap gap-2 mb-4">
          {hotel.highlights.map((tag) => (
            <li
              key={tag}
              className="rounded-full px-2.5 py-1 text-xs"
              style={{ backgroundColor: 'var(--background)', color: 'var(--card-text-secondary)', border: '1px solid var(--card-border)' }}
            >
              {tag}
            </li>
          ))}
        </ul>
      )}

      {hotel.bookingUrl && (
        <div className="mt-auto pt-2">
          <a
            href={hotel.bookingUrl}
            target="_blank"
            rel="sponsored noopener noreferrer"
            className="block w-full text-center py-2.5 px-4 rounded-lg font-semibold text-white transition-opacity hover:opacity-90"
            style={{ backgroundColor: 'var(--accent-orange)' }}
          >
            Check live rates
          </a>
          <p className="text-xs text-center mt-2" style={{ color: 'var(--card-text-secondary)' }}>
            Prices and availability on the booking site
          </p>
        </div>
      )}
    </div>
  );
}
