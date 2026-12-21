import Image from 'next/image';
import { copy } from '@/lib/copy';

/**
 * The OtterOtter mark: two otters curled as a yin-yang. At header size it reads as a round two-tone
 * O; the otters show from about 96 pixels. The sources and the lockup live in `docs/brand/`. It
 * only ever sits beside the product name, so it has empty alt text and screen readers skip it.
 */
export function OtterMark({ className = 'h-7 w-7' }: { className?: string }) {
  return (
    <Image
      src="/otterotter-mark.svg"
      alt=""
      width={28}
      height={28}
      unoptimized
      className={`shrink-0 ${className}`}
    />
  );
}

/** The mark and the product name together, for the top of each screen. */
export function BrandName() {
  return (
    <span className="inline-flex items-center gap-2">
      <OtterMark />
      {copy.app.name}
    </span>
  );
}
