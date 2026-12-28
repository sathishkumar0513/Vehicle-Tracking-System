import { useEffect, useState } from "react";
import { UserPlus, Users, XCircle } from "lucide-react";

import { DetailRow, IdValue } from "@/components/DetailFields";
import {
  USER_STATUSES,
  roleClass,
  roleLabel,
  userStatusClass,
  userStatusLabel,
  type EditUserFormValues,
  type InviteFormValues,
} from "@/features/users/presentation";
import type { CompanyUserRead, RoleRead } from "@/types/api";
import { formatDateTime } from "@/utils/format";

interface UsersPanelProps {
  mode: "empty" | "view" | "invite" | "edit";
  user: CompanyUserRead | null;
  roles: RoleRead[];
  isSelf: boolean;
  inviteForm: InviteFormValues | null;
  editForm: EditUserFormValues | null;
  canInvite: boolean;
  canUpdate: boolean;
  canRemove: boolean;
  saving: boolean;
  error: string | null;
  removing: boolean;
  removeError: string | null;
  onInviteChange: (patch: Partial<InviteFormValues>) => void;
  onEditChange: (patch: Partial<EditUserFormValues>) => void;
  onSubmitInvite: () => void;
  onSubmitEdit: () => void;
  onCancel: () => void;
  onEdit: () => void;
  onRemove: () => void;
}

const INPUT_CLASS =
  "mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 outline-none transition focus:border-brand-500 focus:ring-2 focus:ring-brand-100";

const LABEL_CLASS = "block text-xs font-medium text-slate-700";

function RoleOptions({ value, roles }: { value: string; roles: RoleRead[] }) {
  const known = roles.some((role) => role.code === value);
  return (
    <>
      {roles.map((role) => (
        <option key={role.code} value={role.code}>
          {role.name}
        </option>
      ))}
      {!known && value ? <option value={value}>{roleLabel(value)}</option> : null}
    </>
  );
}

export function UsersPanel({
  mode,
  user,
  roles,
  isSelf,
  inviteForm,
  editForm,
  canInvite,
  canUpdate,
  canRemove,
  saving,
  error,
  removing,
  removeError,
  onInviteChange,
  onEditChange,
  onSubmitInvite,
  onSubmitEdit,
  onCancel,
  onEdit,
  onRemove,
}: UsersPanelProps) {
  const [confirmRemove, setConfirmRemove] = useState(false);
  const canRemoveUser = canRemove && !isSelf;

  useEffect(() => {
    setConfirmRemove(false);
  }, [user?.user_id]);

  if (mode === "invite" && inviteForm) {
    return (
      <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <form
            className="max-w-2xl rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
            onSubmit={(event) => {
              event.preventDefault();
              onSubmitInvite();
            }}
          >
            <h2 className="text-base font-semibold text-slate-900">Invite user</h2>
            <p className="mt-1 text-xs text-slate-500">
              For a new user, enter a full name and a password of at least 10 characters. To add
              an existing SAJO VTS user, enter only the email and role.
            </p>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className={LABEL_CLASS}>
                Email
                <input
                  type="email"
                  required
                  maxLength={254}
                  value={inviteForm.email}
                  onChange={(event) => onInviteChange({ email: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="For example: name@company.in"
                />
              </label>

              <label className={LABEL_CLASS}>
                Role
                <select
                  value={inviteForm.role}
                  onChange={(event) => onInviteChange({ role: event.target.value })}
                  className={INPUT_CLASS}
                >
                  <RoleOptions value={inviteForm.role} roles={roles} />
                </select>
              </label>

              <label className={LABEL_CLASS}>
                Full name
                <input
                  type="text"
                  maxLength={200}
                  value={inviteForm.fullName}
                  onChange={(event) => onInviteChange({ fullName: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="Required for a new user"
                />
              </label>

              <label className={LABEL_CLASS}>
                Password
                <input
                  type="password"
                  maxLength={128}
                  autoComplete="new-password"
                  value={inviteForm.password}
                  onChange={(event) => onInviteChange({ password: event.target.value })}
                  className={INPUT_CLASS}
                  placeholder="At least 10 characters for a new user"
                />
              </label>

              <label className={LABEL_CLASS}>
                Phone
                <input
                  type="text"
                  maxLength={40}
                  value={inviteForm.phone}
                  onChange={(event) => onInviteChange({ phone: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>
            </div>

            {error ? (
              <p className="mt-3 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                <XCircle size={14} className="mt-0.5 shrink-0" />
                {error}
              </p>
            ) : null}

            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <UserPlus size={14} />
                {saving ? "Inviting..." : "Invite user"}
              </button>
              <button
                type="button"
                onClick={onCancel}
                disabled={saving}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      </section>
    );
  }

  if (mode === "edit" && editForm && user) {
    return (
      <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <form
            className="max-w-2xl rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
            onSubmit={(event) => {
              event.preventDefault();
              onSubmitEdit();
            }}
          >
            <h2 className="text-base font-semibold text-slate-900">Edit user</h2>
            <p className="mt-1 text-xs text-slate-500">{user.email}</p>

            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              <label className={LABEL_CLASS}>
                Full name
                <input
                  type="text"
                  required
                  minLength={2}
                  maxLength={200}
                  value={editForm.fullName}
                  onChange={(event) => onEditChange({ fullName: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Phone
                <input
                  type="text"
                  maxLength={40}
                  value={editForm.phone}
                  onChange={(event) => onEditChange({ phone: event.target.value })}
                  className={INPUT_CLASS}
                />
              </label>

              <label className={LABEL_CLASS}>
                Role
                <select
                  value={editForm.role}
                  onChange={(event) => onEditChange({ role: event.target.value })}
                  className={INPUT_CLASS}
                >
                  <RoleOptions value={editForm.role} roles={roles} />
                </select>
              </label>

              <label className={LABEL_CLASS}>
                Status
                <select
                  value={editForm.status}
                  onChange={(event) => onEditChange({ status: event.target.value })}
                  className={INPUT_CLASS}
                >
                  {USER_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {userStatusLabel(status)}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {isSelf ? (
              <p className="mt-3 text-xs text-slate-500">
                This is your account. You cannot suspend your own membership.
              </p>
            ) : null}

            {error ? (
              <p className="mt-3 flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                <XCircle size={14} className="mt-0.5 shrink-0" />
                {error}
              </p>
            ) : null}

            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-1.5 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Users size={14} />
                {saving ? "Saving..." : "Save changes"}
              </button>
              <button
                type="button"
                onClick={onCancel}
                disabled={saving}
                className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      </section>
    );
  }

  if (mode === "view" && user) {
    return (
      <section className="flex min-h-0 flex-1 flex-col bg-slate-50">
        <div className="min-h-0 flex-1 overflow-y-auto p-4 sm:p-5">
          <div className="max-w-2xl space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${userStatusClass(user.status)}`}
                >
                  {userStatusLabel(user.status)}
                </span>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${roleClass(user.role)}`}
                >
                  {roleLabel(user.role, roles)}
                </span>
                {isSelf ? (
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-medium text-slate-600">
                    You
                  </span>
                ) : null}
              </div>
              <h2 className="mt-2 text-base font-semibold text-slate-900">{user.full_name}</h2>
              <p className="mt-1 text-xs text-slate-600">{user.email}</p>

              <div className="mt-4 space-y-2">
                {!canUpdate && !canRemoveUser ? (
                  <p className="text-xs text-slate-500">
                    Your role can view users but cannot edit or remove them.
                  </p>
                ) : null}

                {canUpdate ? (
                  <button
                    type="button"
                    onClick={onEdit}
                    className="rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                  >
                    Edit user
                  </button>
                ) : canRemoveUser ? (
                  <p className="text-xs text-slate-500">
                    Your role can view users but cannot edit them.
                  </p>
                ) : null}

                {canRemoveUser ? (
                  confirmRemove ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs text-slate-600">
                        Remove {user.full_name} from this company?
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setConfirmRemove(false);
                          onRemove();
                        }}
                        disabled={removing}
                        className="rounded-md bg-rose-600 px-2 py-1 text-[11px] font-medium text-white transition hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {removing ? "Removing..." : "Confirm remove"}
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmRemove(false)}
                        disabled={removing}
                        className="rounded-md border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmRemove(true)}
                      className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 transition hover:bg-rose-50"
                    >
                      Remove user
                    </button>
                  )
                ) : isSelf ? null : canUpdate ? (
                  <p className="text-xs text-slate-500">
                    Your role can view users but cannot remove them.
                  </p>
                ) : null}

                {isSelf ? (
                  <p className="text-xs text-slate-500">
                    This is your account. You cannot suspend or remove yourself.
                  </p>
                ) : null}

                {removeError ? (
                  <p className="flex items-start gap-1.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                    <XCircle size={14} className="mt-0.5 shrink-0" />
                    {removeError}
                  </p>
                ) : null}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <h3 className="text-sm font-semibold text-slate-800">User details</h3>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3">
                <DetailRow label="Role">{roleLabel(user.role, roles)}</DetailRow>
                <DetailRow label="Status">{userStatusLabel(user.status)}</DetailRow>
                <DetailRow label="Email">{user.email}</DetailRow>
                <DetailRow label="Phone">{user.phone || "—"}</DetailRow>
                <DetailRow label="Joined">
                  {user.joined_at ? formatDateTime(user.joined_at) : "—"}
                </DetailRow>
                <DetailRow label="Last login">
                  {user.last_login_at ? formatDateTime(user.last_login_at) : "Never"}
                </DetailRow>
                <DetailRow label="User ID">
                  <IdValue id={user.user_id} />
                </DetailRow>
              </dl>
            </div>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="flex min-h-0 flex-1 items-center justify-center bg-slate-50 p-6 text-center text-sm text-slate-500">
      <p>
        {canInvite
          ? "Select a user to view or edit them, or invite a new user."
          : "Select a user to see their details."}
      </p>
    </section>
  );
}
