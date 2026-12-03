import DOMPurify from 'dompurify';

const ALLOWED_TAGS = [
  'a', 'b', 'blockquote', 'br', 'code', 'em', 'i', 'li', 'ol', 'p',
  'pre', 's', 'strong', 'u', 'ul',
];
const ALLOWED_ATTR = ['href', 'title'];
const SAFE_HREF = /^(?:https?:\/\/|mailto:|#|\/(?!\/))/i;
let hookInstalled = false;

function installHook() {
  if (hookInstalled) return;
  hookInstalled = true;
  DOMPurify.addHook('afterSanitizeAttributes', (node) => {
    if (!node || node.nodeName !== 'A') return;
    const href = node.getAttribute('href');
    if (href === null) return;
    if (!SAFE_HREF.test(href.trim())) {
      node.removeAttribute('href');
      node.removeAttribute('target');
      node.removeAttribute('rel');
      return;
    }
    node.setAttribute('target', '_blank');
    node.setAttribute('rel', 'noopener noreferrer');
  });
}

export function sanitize(html) {
  installHook();
  return DOMPurify.sanitize(typeof html === 'string' ? html : '', {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
    ALLOW_DATA_ATTR: false,
    ALLOW_ARIA_ATTR: false,
    ALLOW_UNKNOWN_PROTOCOLS: false,
    SANITIZE_NAMED_PROPS: true,
  });
}
