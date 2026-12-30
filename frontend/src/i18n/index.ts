import en from '@/locales/en.json';
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import './types';

void i18n.use(initReactI18next).init({
  resources: {
    en: {
      translation: en,
    },
  },
  lng: 'en',
  fallbackLng: 'en',
  interpolation: {
    escapeValue: false,
  },
});
