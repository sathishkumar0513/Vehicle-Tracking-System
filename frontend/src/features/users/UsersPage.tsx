import { useEffect, useState } from "react";
import { Plus, RefreshCw, TriangleAlert, Users } from "lucide-react";

import { AppShell } from "@/components/AppShell";
import { MobileDetailBar } from "@/components/MobileDetailBar";
import { useIsMobile } from "@/hooks/useIsMobile";
import { UsersPanel } from "@/features/users/UsersPanel";
import {
  defaultInviteForm,
  editFormFrom,
  roleClass,
  roleLabel,
  userStatusClass,
  userStatusLabel,
  type EditUserFormValues,
  type InviteFormValues,
} from "@/features/users/presentation";
import {
  fetchRoles,
  fetchUsers,
  inviteUser,
  removeUser,
  updateUser,
} from "@/services/api";
import { useAuthStore } from "@/stores/auth";
import type { CompanyUserRead, RoleRead } from "@/types/api";

const INPUT_CLASS =
  "rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-xs font-normal normal-case tracking-normal text-slate-700 focus:border-brand-500 focus:outline-none";

function errorMessage(caught: unknown, fallback: string): string {
  return caught instanceof Error ? caught.message : fallback;
}

export function UsersPage() {
  const permissions = useAuthStore((state) => state.permissions);
  const currentUserId = useAuthStore((state) => state.user?.id ?? null);
  const canInvite = permissions.includes("users.invite");
  const canUpdate = permissions.includes("users.update");
  const canRemove = permissions.includes("users.remove");
  const canReadRoles = permissions.includes("roles.read");

  const [users, setUsers] = useState<CompanyUserRead[]>([]);
  const [roles, setRoles] = useState<RoleRead[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [listNonce, setListNonce] = useState(0);
  const [searchInput, setSearchInput] = useState("");

  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [inviteForm, setInviteForm] = useState<InviteFormValues | null>(null);
  const [editForm, setEditForm] = useState<EditUserFormValues | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [removing, setRemoving] = useState(false);
  const [removeError, setRemoveError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);
    fetchUsers()
      .then((items) => {
        if (!cancelled) {
          setUsers(items);
        }
      })
      .catch((caught: unknown) => {
        if (!cancelled) {
          setListError(errorMessage(caught, "Could not load users."));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setListLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [listNonce]);

  useEffect(() => {
    if (!canReadRoles || (!canInvite && !canUpdate)) {
      return;
    }
    let cancelled = false;
    fetchRoles()
      .then((items) => {
        if (!cancelled) {
          setRoles(items);
        }
      })
      .catch(() => {
        // Role labels and options fall back to known role codes.
      });
    return () => {
      cancelled = true;
    };
  }, [canReadRoles, canInvite, canUpdate]);

  const term = searchInput.trim().toLowerCase();
  const visibleUsers = term
    ? users.filter(
        (user) =>
          user.full_name.toLowerCase().includes(term) ||
          user.email.toLowerCase().includes(term) ||
          (user.phone ?? "").toLowerCase().includes(term),
      )
    : users;
  const selectedUser = users.find((user) => user.user_id === selectedUserId) ?? null;

  const selectUser = (userId: string) => {
    setSelectedUserId(userId);
    setInviteForm(null);
    setEditForm(null);
    setFormError(null);
    setRemoveError(null);
  };

  const startInvite = () => {
    setSelectedUserId(null);
    setEditForm(null);
    setRemoveError(null);
    setFormError(null);
    setInviteForm(defaultInviteForm(roles.map((role) => role.code)));
  };

  const startEdit = (user: CompanyUserRead) => {
    setSelectedUserId(user.user_id);
    setInviteForm(null);
    setRemoveError(null);
    setFormError(null);
    setEditForm(editFormFrom(user));
  };

  const cancelForm = () => {
    setInviteForm(null);
    setEditForm(null);
    setFormError(null);
  };

  const refresh = () => {
    setListNonce((value) => value + 1);
  };

  const saveInvite = async () => {
    if (!inviteForm || saving) {
      return;
    }
    setFormError(null);
    const email = inviteForm.email.trim();
    if (!email || !email.includes("@")) {
      setFormError("Enter a valid email address.");
      return;
    }
    if (!inviteForm.role) {
      setFormError("Select a role.");
      return;
    }
    const fullName = inviteForm.fullName.trim();
    if (fullName && fullName.length < 2) {
      setFormError("Full name must be at least 2 characters.");
      return;
    }
    if (inviteForm.password && inviteForm.password.length < 10) {
      setFormError("Password must be at least 10 characters.");
      return;
    }
    setSaving(true);
    try {
      const saved = await inviteUser({
        email,
        role: inviteForm.role,
        full_name: fullName || null,
        password: inviteForm.password || null,
        phone: inviteForm.phone.trim() || null,
      });
      setInviteForm(null);
      setSelectedUserId(saved.user_id);
      refresh();
    } catch (caught) {
      setFormError(errorMessage(caught, "Could not invite the user."));
    } finally {
      setSaving(false);
    }
  };

  const saveEdit = async () => {
    if (!editForm || !selectedUserId || saving) {
      return;
    }
    setFormError(null);
    const fullName = editForm.fullName.trim();
    if (fullName.length < 2) {
      setFormError("Full name must be at least 2 characters.");
      return;
    }
    if (!editForm.role) {
      setFormError("Select a role.");
      return;
    }
    setSaving(true);
    try {
      await updateUser(selectedUserId, {
        full_name: fullName,
        phone: editForm.phone.trim(),
        role: editForm.role,
        status: editForm.status,
      });
      setEditForm(null);
      refresh();
    } catch (caught) {
      setFormError(errorMessage(caught, "Could not update the user."));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (user: CompanyUserRead) => {
    if (removing) {
      return;
    }
    setRemoving(true);
    setRemoveError(null);
    try {
      await removeUser(user.user_id);
      if (selectedUserId === user.user_id) {
        setSelectedUserId(null);
      }
      refresh();
    } catch (caught) {
      setRemoveError(errorMessage(caught, "Could not remove the user."));
    } finally {
      setRemoving(false);
    }
  };

  const panelMode = inviteForm
    ? "invite"
    : editForm
      ? "edit"
      : selectedUser
        ? "view"
        : "empty";
  const isMobile = useIsMobile();
  const detailOpen = panelMode !== "empty";
  const closeDetail = () => {
    if (inviteForm || editForm) {
      cancelForm();
    }
    setSelectedUserId(null);
  };

  return (
    <AppShell>
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <section
          className={`${isMobile && detailOpen ? "hidden" : "flex"} w-full shrink-0 flex-col border-b border-slate-200 bg-white lg:flex lg:w-[30rem] lg:border-b-0 lg:border-r`}
        >
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
              <Users size={15} />
              Users
            </h2>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {users.length}
              </span>
              <button
                type="button"
                onClick={refresh}
                className="rounded-md p-1 text-slate-500 transition hover:bg-slate-100 hover:text-slate-800"
                title="Reload users"
                aria-label="Reload users"
              >
                <RefreshCw size={14} className={listLoading ? "animate-spin" : ""} />
              </button>
              {canInvite ? (
                <button
                  type="button"
                  onClick={startInvite}
                  className="inline-flex items-center gap-1 rounded-lg bg-brand-500 px-2.5 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  <Plus size={13} />
                  Invite user
                </button>
              ) : null}
            </div>
          </div>

          <div className="border-b border-slate-100 px-4 py-3">
            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              className={`${INPUT_CLASS} w-full`}
              placeholder="Search name, email or phone"
              aria-label="Search users"
            />
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto p-2">
            {listError ? (
              <div className="m-2 rounded-lg border border-rose-200 bg-rose-50 p-3 text-center">
                <TriangleAlert className="mx-auto text-rose-500" size={18} />
                <p className="mt-1 text-xs text-rose-700">{listError}</p>
                <button
                  type="button"
                  onClick={refresh}
                  className="mt-2 rounded-lg bg-brand-500 px-3 py-1.5 text-xs font-medium text-white transition hover:bg-brand-600"
                >
                  Try again
                </button>
              </div>
            ) : listLoading && users.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">Loading users...</p>
            ) : visibleUsers.length === 0 ? (
              <p className="px-2 py-4 text-xs text-slate-500">
                {users.length === 0
                  ? canInvite
                    ? "No users in this company yet. Use Invite user to add one."
                    : "No users in this company yet."
                  : "No users match this search."}
              </p>
            ) : (
              <ul className="space-y-1.5">
                {visibleUsers.map((user) => {
                  const selected = user.user_id === selectedUserId;
                  const isSelf = user.user_id === currentUserId;
                  return (
                    <li key={user.user_id}>
                      <button
                        type="button"
                        onClick={() => selectUser(user.user_id)}
                        className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                          selected
                            ? "border-brand-200 bg-brand-50/60 ring-1 ring-brand-100"
                            : "border-slate-100 hover:bg-slate-50"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex min-w-0 items-center gap-1.5">
                            <span className="truncate text-xs font-semibold text-slate-800">
                              {user.full_name}
                            </span>
                            {isSelf ? (
                              <span className="shrink-0 rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
                                You
                              </span>
                            ) : null}
                          </span>
                          <span
                            className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ${userStatusClass(user.status)}`}
                          >
                            {userStatusLabel(user.status)}
                          </span>
                        </div>
                        <p className="mt-1 truncate text-[11px] text-slate-600">{user.email}</p>
                        <p className="mt-1">
                          <span
                            className={`inline-block rounded-full px-1.5 py-0.5 text-[10px] font-medium ${roleClass(user.role)}`}
                          >
                            {roleLabel(user.role, roles)}
                          </span>
                        </p>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </section>

        <div
          className={`${isMobile && !detailOpen ? "hidden" : "flex"} min-h-0 flex-1 flex-col lg:flex`}
        >
          {isMobile && detailOpen ? (
            <MobileDetailBar
              title={inviteForm ? "Invite user" : editForm ? "Edit user" : "User"}
              onBack={closeDetail}
            />
          ) : null}
          <UsersPanel
            mode={panelMode}
            user={selectedUser}
            roles={roles}
            isSelf={selectedUser !== null && selectedUser.user_id === currentUserId}
            inviteForm={inviteForm}
            editForm={editForm}
            canInvite={canInvite}
            canUpdate={canUpdate}
            canRemove={canRemove}
            saving={saving}
            error={formError}
            removing={removing}
            removeError={removeError}
            onInviteChange={(patch) =>
              setInviteForm((current) => (current ? { ...current, ...patch } : current))
            }
            onEditChange={(patch) =>
              setEditForm((current) => (current ? { ...current, ...patch } : current))
            }
            onSubmitInvite={() => void saveInvite()}
            onSubmitEdit={() => void saveEdit()}
            onCancel={cancelForm}
            onEdit={() => {
              if (selectedUser) {
                startEdit(selectedUser);
              }
            }}
            onRemove={() => {
              if (selectedUser) {
                void remove(selectedUser);
              }
            }}
          />
        </div>
      </main>
    </AppShell>
  );
}
