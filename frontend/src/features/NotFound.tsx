import { useAuth, HOME } from '@/auth/AuthProvider';
import { EmptyState, LinkButton } from '@/ui';

export function NotFound() {
  const { me } = useAuth();
  return (
    <EmptyState icon="search" title="This page does not exist" action={<LinkButton to={me ? HOME[me.role] : '/login'} variant="primary">Go to your start page</LinkButton>}>
      The address may be mistyped, or the page may belong to another role.
    </EmptyState>
  );
}
