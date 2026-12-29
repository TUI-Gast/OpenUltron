import { useEffect, useState } from 'react';
import { Download } from 'lucide-react';

type InstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed'; platform: string }>;
};

declare global {
  interface Window {
    __gastInstallPrompt?: InstallPromptEvent;
  }
}

/**
 * Shows Chrome's native install prompt when the browser says this PWA is
 * installable. The browser remains responsible for eligibility and install.
 */
export function InstallAppButton() {
  const [installPrompt, setInstallPrompt] = useState<InstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(false);

  useEffect(() => {
    const isStandalone = window.matchMedia('(display-mode: standalone)').matches
      || (navigator as Navigator & { standalone?: boolean }).standalone === true;
    if (isStandalone) {
      setInstalled(true);
      return;
    }

    const onBeforeInstall = (event: Event) => {
      event.preventDefault();
      const promptEvent = event as InstallPromptEvent;
      window.__gastInstallPrompt = promptEvent;
      setInstallPrompt(promptEvent);
    };
    const onInstalled = () => {
      window.__gastInstallPrompt = undefined;
      setInstallPrompt(null);
      setInstalled(true);
    };

    window.addEventListener('beforeinstallprompt', onBeforeInstall);
    window.addEventListener('appinstalled', onInstalled);
    return () => {
      window.removeEventListener('beforeinstallprompt', onBeforeInstall);
      window.removeEventListener('appinstalled', onInstalled);
    };
  }, []);

  const install = async () => {
    if (!installPrompt) return;
    try {
      await installPrompt.prompt();
      await installPrompt.userChoice;
    } finally {
      // Chrome consumes each beforeinstallprompt event, even when dismissed.
      setInstallPrompt(null);
      window.__gastInstallPrompt = undefined;
    }
  };

  if (installed || !installPrompt) return null;

  return (
    <button
      type="button"
      onClick={install}
      className="fixed bottom-5 right-5 z-[100] inline-flex items-center gap-2 rounded-full border border-white/15 bg-[#202027] px-4 py-3 text-sm font-medium text-white shadow-xl transition hover:bg-[#30303a] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/70"
      aria-label="Install Gast on this device"
    >
      <Download size={16} aria-hidden="true" />
      Install Gast
    </button>
  );
}
