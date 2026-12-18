import assert from 'node:assert/strict';
import test from 'node:test';
import { LOGIN_WORKSPACES, loginDestination, loginWorkspace, safeLoginReturnPath } from './login.ts';

test('four public workspaces map monitoring Admin to observer without exposing a reviewer card', () => {
  assert.equal(LOGIN_WORKSPACES.length, 4);
  assert.deepEqual(LOGIN_WORKSPACES.map(workspace => workspace.key), ['customer', 'contractor', 'supplier', 'admin']);
  assert.equal(loginWorkspace('admin')?.role, 'observer');
  assert.equal(loginWorkspace('reviewer')?.role, 'admin');
  assert.equal(loginWorkspace('customer')?.role, 'customer');
  assert.equal(loginWorkspace(null), null);
  assert.equal(loginWorkspace('owner'), null);
  assert.equal(loginWorkspace('observer'), null);
});

test('login return paths reject open redirects, encoded escapes and login loops', () => {
  for (const value of [null, '', 'https://outside.example', '//outside.example', '/\\outside.example',
    '/%5coutside.example', '/%2f%2foutside.example', '/%252f%252foutside.example',
    'javascript:alert(1)', ' /marketplace', '/marketplace\n', '/marketplace%0a', '/%zz',
    '/login', '/login?next=/login', '/marketplace/../login', '/%6cogin', '/api/v1/auth/logout']) {
    assert.equal(safeLoginReturnPath(value), null, String(value));
  }
  assert.equal(safeLoginReturnPath('/marketplace/projects/example?tab=bids#proposal'),
    '/marketplace/projects/example?tab=bids#proposal');
});

test('landing pages follow the authenticated membership and permit only relevant application paths', () => {
  assert.equal(loginDestination('customer', null), '/marketplace');
  assert.equal(loginDestination('contractor', null), '/marketplace');
  assert.equal(loginDestination('supplier', null), '/marketplace');
  assert.equal(loginDestination('observer', null), '/admin');
  assert.equal(loginDestination('admin', null), '/workspace');
  assert.equal(loginDestination('supplier', '/marketplace/requests/example'), '/marketplace/requests/example');
  assert.equal(loginDestination('customer', '/admin'), '/marketplace');
  assert.equal(loginDestination('observer', '/marketplace'), '/admin');
  assert.equal(loginDestination('observer', '/admin/feedback'), '/admin/feedback');
  assert.equal(loginDestination('admin', '/projects/example'), '/projects/example');
  assert.equal(loginDestination('admin', '/admin'), '/workspace');
});
