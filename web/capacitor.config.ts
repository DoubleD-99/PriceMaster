import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'com.pricemaster.app',
  appName: 'PriceMaster',
  webDir: 'dist',
  // APK содержит собранную статику приложения и работает как локальный PWA.
  // API-адрес задаётся VITE_API_BASE_URL при сборке; без сети открываются
  // кэшированные экраны с жёлтым предупреждением и кнопкой обновления.
};

export default config;
