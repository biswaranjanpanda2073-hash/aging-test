import { describe, it, expect } from 'vitest';
import {
  canDeleteDevice,
  canExportExcel,
  canManageUsers,
  canRestartDevice,
  formatRoleLabel,
} from './authStore';

describe('authStore role permissions', () => {
  it('grants admin full access including user management', () => {
    expect(canManageUsers('admin')).toBe(true);
    expect(canDeleteDevice('admin')).toBe(true);
    expect(canRestartDevice('admin')).toBe(true);
    expect(canExportExcel('admin')).toBe(true);
  });

  it('grants supervisor delete/restart/export but not user management', () => {
    expect(canManageUsers('supervisor')).toBe(false);
    expect(canDeleteDevice('supervisor')).toBe(true);
    expect(canRestartDevice('supervisor')).toBe(true);
    expect(canExportExcel('supervisor')).toBe(true);
  });

  it('grants quality restart/export but not delete or user management', () => {
    expect(canManageUsers('quality')).toBe(false);
    expect(canDeleteDevice('quality')).toBe(false);
    expect(canRestartDevice('quality')).toBe(true);
    expect(canExportExcel('quality')).toBe(true);
  });

  it('restricts operator from admin/supervisor/quality-only actions', () => {
    expect(canManageUsers('operator')).toBe(false);
    expect(canDeleteDevice('operator')).toBe(false);
    expect(canRestartDevice('operator')).toBe(false);
    expect(canExportExcel('operator')).toBe(false);
  });

  it('formats role labels cleanly', () => {
    expect(formatRoleLabel('admin')).toBe('Admin');
    expect(formatRoleLabel('supervisor')).toBe('Supervisor');
    expect(formatRoleLabel('quality')).toBe('Quality');
    expect(formatRoleLabel('operator')).toBe('Operator');
  });
});
