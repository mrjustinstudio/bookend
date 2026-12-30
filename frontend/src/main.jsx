import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter } from 'react-router';
import App from './App.jsx';
import { getBase } from './base.js';
import { inApp, noteInApp } from './inApp.js';
import { watchLook } from './look.js';
import { setLanguage, startingLanguage } from './i18n.js';
import './index.css';

noteInApp();
if (inApp()) document.documentElement.classList.add('in-app');
watchLook();

// The words come in the last language used in this browser (or its own)
// from the first page; signing in switches to the account's.
setLanguage(startingLanguage()).finally(() => {
  ReactDOM.createRoot(document.getElementById('root')).render(
    <React.StrictMode>
      <BrowserRouter basename={getBase() || undefined}>
        <App />
      </BrowserRouter>
    </React.StrictMode>,
  );
});
