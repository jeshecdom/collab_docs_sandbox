import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import App from './App';

function renderApplicationAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe('placeholder routes', () => {
  it.each([
    ['/login', 'Log in'],
    ['/signup', 'Sign up'],
    ['/', 'Documents'],
    ['/documents/7', 'Document'],
    ['/nowhere', 'Page not found'],
  ])('renders %s', (path, heading) => {
    renderApplicationAt(path);

    expect(screen.getByRole('heading', { name: heading })).toBeInTheDocument();
  });
});
