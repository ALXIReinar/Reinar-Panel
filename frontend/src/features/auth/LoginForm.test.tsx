import { ApiError } from '@/api/errors';
import { LoginForm } from '@/features/auth/LoginForm';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

describe('LoginForm', () => {
  // Ловит отсутствие клиентской валидации минимальной длины логина и пустого пароля
  it('blocks submit when login is too short or password is empty', async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    render(<LoginForm onSubmit={onSubmit} isSubmitting={false} serverError={null} />);

    await user.type(screen.getByLabelText('Administrator login'), 'ab');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByText('Login must be at least 3 characters')).toBeInTheDocument();
    expect(screen.getByText('Password is required')).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  // Ловит потерю отображения серверной ошибки 401 (сырая строка от /public/admins/login)
  it('renders alert with backend message on 401 error', () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    const error = new ApiError({
      status: 401,
      message: 'Требуется повторная аутентификация',
    });

    render(<LoginForm onSubmit={onSubmit} isSubmitting={false} serverError={error} />);

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Invalid login or password. Please try again.');
    expect(alert).toHaveTextContent('Требуется повторная аутентификация');
  });

  // Ловит поломку передачи учётных данных в обработчик сабмита
  it('submits valid login and password values', async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn().mockResolvedValue(undefined);

    render(<LoginForm onSubmit={onSubmit} isSubmitting={false} serverError={null} />);

    await user.type(screen.getByLabelText('Administrator login'), 'admin');
    await user.type(screen.getByLabelText('Password'), 'DevAdmin1!');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(onSubmit).toHaveBeenCalledWith({
      login: 'admin',
      passw: 'DevAdmin1!',
    });
  });
});
