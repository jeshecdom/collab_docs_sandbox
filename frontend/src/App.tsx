import { useRoutes } from 'react-router-dom';
import { applicationRoutes } from './routes';

export default function App() {
  return useRoutes(applicationRoutes);
}
