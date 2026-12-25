// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Image/index.jsx
// Static image / logo widget. Source is either an uploaded Baserow user-file
// (config.srcMode==='upload' -> served via /api/file proxy, keeps auth) or a
// public URL (config.srcMode==='url' -> config.src, can change dynamically).
// Always rendered with <img loading="lazy"> (NOT CSS background-image, which
// the browser fetches+decodes eagerly — see key-learnings). Optional frame
// (None/Border/Card + bg tint) shared with Text/Stat/sections via WidgetFrame.
//
// config: { srcMode, fileName, mimeType, src, fit:'contain'|'cover',
//           align:'left'|'center'|'right', alt, href, frameStyle, bgColor,
//           title, titleMode, titleIcon, description, descriptionMode,
//           descriptionIcon }   <- T1053 S9, shared CommonFields keys
import { useState } from 'react';
import { Image as ImageIcon, ImageOff } from 'lucide-react';
import WidgetFrame from '../../components/WidgetFrame';
import WidgetHeader from '../../components/WidgetHeader';   // T1053 S9
import { HEADING_SIZE } from '../../utils/textSizes';   // T2182
import { useImageDomains, proxiedImageSrc } from '../../utils/imageDomains';
import { fileTokenQS } from '../../utils/attachmentThumb';   // T2615
import { useFileLinks } from '../../hooks/useFileLinks';
import { safeHref } from '../../utils/safeUrl';

// Build the served URL for an image config (single source — reused by the config
// preview in DisplayTabs would duplicate this, kept local to the widget render).
export function resolveImageSrc(config = {}) {
  if (config.srcMode === 'upload' && config.fileName) {
    // T137: config GET mints fileSig/fileExp for config-stored images.
    const tok = fileTokenQS({ name: config.fileName, sig: config.fileSig, exp: config.fileExp });
    return `/api/file?name=${encodeURIComponent(config.fileName)}&inline=true&mime_type=${encodeURIComponent(config.mimeType || 'image/png')}${tok}`;
  }
  return (config.src || '').trim();
}

// T2180: shared with the config panel's preview, so both say the same thing.
// Remote images are usually stopped by the browser's content policy (img-src does
// not list other sites), and some hosts refuse hot-linking -- Copy into EDABLO
// stores the file here, where neither applies.
export const IMAGE_LOAD_ERROR = 'This image could not be loaded.';
export const IMAGE_LINK_HINT = 'Images from other websites may be blocked. Ask the workspace owner to allow the website under Workspace > API access, use Copy into edablo in the widget settings, or upload the file.';

export default function ImageWidget({ config = {} }) {
  useFileLinks();   // T2615
  const domains = useImageDomains();   // T2385: sites the owner allows -> served through our server
  const src   = proxiedImageSrc(resolveImageSrc(config), domains);
  const fit   = config.fit === 'cover' ? 'cover' : 'contain';
  const align = config.align ?? 'center';
  const justify = align === 'left' ? 'flex-start' : align === 'right' ? 'flex-end' : 'center';
  const href  = safeHref(config.href || '');   // T2413: http(s) or site path only
  // T2180 (tester #37): a link that does not load used to leave an empty box with
  // no word of why. The failure is remembered per SRC, so editing the link clears it.
  const [failedSrc, setFailedSrc] = useState(null);
  const failed = !!src && failedSrc === src;

  const img = (
    <img
      src={src}
      alt={config.alt || ''}
      loading="lazy"
      onError={() => setFailedSrc(src)}
      style={{
        maxWidth: '100%',
        maxHeight: '100%',
        width:  fit === 'cover' ? '100%' : 'auto',
        height: fit === 'cover' ? '100%' : 'auto',
        objectFit: fit,
        objectPosition: align,
        display: 'block',
      }}
    />
  );

  const inner = failed ? (
    <div className="flex flex-col items-center gap-1 px-3 text-center text-fg-faint text-xs select-none">
      <ImageOff size={24} strokeWidth={1.5} />
      <span>{IMAGE_LOAD_ERROR}</span>
      {config.srcMode !== 'upload' && <span>{IMAGE_LINK_HINT}</span>}
    </div>
  ) : src ? (
    href
      ? <a href={href} target="_blank" rel="noopener noreferrer"
          style={{ display: 'inline-flex', maxWidth: '100%', maxHeight: '100%' }}>{img}</a>
      : img
  ) : (
    <div className="flex flex-col items-center gap-1 text-fg-faint text-xs select-none">
      <ImageIcon size={24} strokeWidth={1.5} />
      <span>No image</span>
    </div>
  );

  // T1053 S9: the image was the ONLY widget with no header, which is why it was
  // excluded from the shared CommonFields block in the panel. WidgetHeader
  // returns null when there is no title and no description (hasAny), so an image
  // configured before this change occupies exactly the same pixels as before --
  // the header costs height only once someone types a title.
  // The header follows the IMAGE's alignment: a centred logo with a left-flushed
  // caption reads as a mistake.
  const headerAlign = config.align ?? 'center';
  return (
    <WidgetFrame frameStyle={config.frameStyle} bgColor={config.bgColor}>
      <div className="h-full w-full flex flex-col overflow-hidden">
        <WidgetHeader
          title={config.title ?? ''} titleMode={config.titleMode ?? 'visible'} titleIcon={config.titleIcon ?? null}
          description={config.description ?? ''}
          descriptionMode={config.descriptionMode ?? (config.description ? 'visible' : 'off')}
          descriptionIcon={config.descriptionIcon ?? null}
          align={headerAlign}
          // T2182: the size buttons in Title & frame wrote headingSize and the image
          // never read it -- every other widget passes it through HEADING_SIZE. The
          // default matches the button the panel shows as selected (sm).
          titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[config.headingSize ?? 'sm'] ?? 'text-sm')}
          className="px-2 pt-1 shrink-0"
        />
        <div className="flex-1 min-h-0 w-full flex items-center overflow-hidden" style={{ justifyContent: justify }}>
          {inner}
        </div>
      </div>
    </WidgetFrame>
  );
}
