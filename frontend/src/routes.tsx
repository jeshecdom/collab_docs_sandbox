import type { RouteObject } from 'react-router-dom';
import DocumentPage from './pages/DocumentPage';
import DocumentsPage from './pages/DocumentsPage';
import LoginPage from './pages/LoginPage';
import NotFoundPage from './pages/NotFoundPage';
import SignupPage from './pages/SignupPage';

// Route protection (logged-in only / logged-out only) arrives with authentication in M6.
export const applicationRoutes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  { path: '/signup', element: <SignupPage /> },
  { path: '/', element: <DocumentsPage /> },
  { path: '/documents/:documentId', element: <DocumentPage /> },
  { path: '*', element: <NotFoundPage /> },
];
