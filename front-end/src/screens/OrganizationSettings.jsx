import React, { useState, useEffect } from 'react';
import { Users, Mail, UserPlus, ShieldAlert, Trash2, Link2, Copy, X, CheckCircle, AlertCircle } from 'lucide-react';
import api from '../utils/api'; // Assuming you have an axios wrapper or fetch utility
import { useAuth } from '../context/AuthContext';
import OrgControls from './OrgControls';

export default function OrganizationSettings() {
    const { user } = useAuth();
    const [members, setMembers] = useState([]);
    const [invites, setInvites] = useState([]);
    const [loading, setLoading] = useState(true);

    // Invite Form State
    const [inviteEmail, setInviteEmail] = useState('');
    const [inviteRole, setInviteRole] = useState('member');
    const [inviting, setInviting] = useState(false);

    const [shared, setShared] = useState(null); // the last invite link: { email, link, copied }

    // Feedback State
    const [toast, setToast] = useState(null);

    useEffect(() => {
        if (user && (user.role === 'owner' || user.role === 'admin')) {
            fetchData();
        }
    }, [user]);

    const fetchData = async () => {
        try {
            setLoading(true);
            const [membersRes, invitesRes] = await Promise.all([
                api.get('/orgs/members'),
                api.get('/orgs/invites')
            ]);
            setMembers(membersRes.data);
            setInvites(invitesRes.data);
        } catch (error) {
            showToast('Failed to load organization data', 'error');
            console.error('Error fetching org data:', error);
        } finally {
            setLoading(false);
        }
    };

    const showToast = (message, type = 'success') => {
        setToast({ message, type });
        setTimeout(() => setToast(null), 3000);
    };

    // The link stays on screen too: some browsers refuse to copy
    const shareLink = async (email, link) => {
        let copied = false;
        try { await navigator.clipboard.writeText(link); copied = true; } catch { /* shown instead */ }
        setShared({ email, link, copied });
    };

    const handleSendInvite = async (e) => {
        e.preventDefault();
        if (!inviteEmail) return;

        setInviting(true);
        try {
            const res = await api.post('/orgs/invites', { email: inviteEmail, role: inviteRole });
            if (res.data.ok) {
                await shareLink(inviteEmail, res.data.invite_link);
                setInviteEmail('');
                setInviteRole('member');
                fetchData(); // Refresh list to show new invite
            } else {
                showToast(res.data.message || 'Failed to create invite', 'error');
            }
        } catch (error) {
            console.error('Invite error:', error);
            const msg = error.response?.data?.detail?.[0]?.msg || error.response?.data?.detail || 'Rate limit exceeded or error occurred';
            showToast(msg, 'error');
        } finally {
            setInviting(false);
        }
    };

    const handleCopyLink = async (invite) => {
        try {
            const res = await api.post(`/orgs/invites/${invite.id}/link`);
            await shareLink(invite.email, res.data.invite_link);
            fetchData();
        } catch (error) {
            showToast('Could not get the invite link', 'error');
            console.error('Invite link error:', error);
        }
    };

    const handleRevokeInvite = async (inviteId) => {
        try {
            await api.delete(`/orgs/invites/${inviteId}`);
            showToast('Invite revoked', 'success');
            // Optimistic update
            setInvites(invites.filter(inv => inv.id !== inviteId));
            setShared(null);
        } catch (error) {
            showToast('Failed to revoke invite', 'error');
            console.error('Revoke error:', error);
        }
    };

    const handleRemoveMember = async (userId) => {
        if (!window.confirm("Are you sure you want to remove this member?")) return;

        try {
            await api.delete(`/orgs/members/${userId}`);
            showToast('Member removed', 'success');
            // Optimistic update
            setMembers(members.filter(m => m.id !== userId));
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to remove member';
            showToast(msg, 'error');
            console.error('Remove member error:', error);
        }
    };

    const handleChangeRole = async (userId, newRole) => {
        if (!window.confirm(`Are you sure you want to change role to ${newRole}? If transferring ownership, you will become an admin.`)) return;

        try {
            await api.patch(`/orgs/members/${userId}`, { role: newRole });
            showToast('Role updated successfully', 'success');
            if (newRole === 'owner') {
                // Force a reload or token refresh here if the current user gave up ownership
                window.location.reload();
            } else {
                fetchData();
            }
        } catch (error) {
            const msg = error.response?.data?.detail || 'Failed to change role';
            showToast(msg, 'error');
            console.error('Change role error:', error);
        }
    }


    if (!user || (user.role !== 'owner' && user.role !== 'admin')) {
        return (
            <div className="flex flex-col items-center justify-center p-8 min-h-screen text-mist font-sans">
                <ShieldAlert size={48} className="text-rose-400 mb-4" />
                <h2 className="text-2xl font-bold text-mist mb-2">Access Denied</h2>
                <p className="text-soft-violet text-center">You do not have permission to view organization settings.</p>
            </div>
        );
    }

    return (
        <div className="flex flex-col p-8 min-h-full text-mist font-sans w-full max-w-4xl mx-auto pb-24">

            {/* Toast Notification */}
            {toast && (
                <div className={`fixed top-6 right-6 z-50 flex items-center gap-2 px-4 py-3 rounded-xl border shadow-xl animate-in fade-in slide-in-from-top-4 ${toast.type === 'error' ? 'bg-rose-500/10 border-rose-500/20 text-rose-400' : 'bg-emerald-500/10 border-emerald-500/20 text-emerald-400'
                    }`}>
                    {toast.type === 'error' ? <AlertCircle size={18} /> : <CheckCircle size={18} />}
                    <span className="font-medium">{toast.message}</span>
                </div>
            )}

            {/* Header */}
            <div className="mb-8">
                <h1 className="text-3xl font-bold text-mist mb-2">Organization Settings</h1>
                <p className="text-soft-violet text-lg">Manage members, sending, data and invites for your workspace.</p>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">

                {/* Main Content Area */}
                <div className="lg:col-span-2 space-y-8">

                    {/* Active Members */}
                    <Section title="Active Members" icon={<Users size={18} />}>
                        {loading ? (
                            <div className="p-8 text-center text-soft-violet animate-pulse">Loading members...</div>
                        ) : members.length === 0 ? (
                            <div className="p-8 text-center text-soft-violet">No members found.</div>
                        ) : (
                            <div className="divide-y divide-overlay/5">
                                {members.map(member => (
                                    <MemberRow
                                        key={member.id}
                                        member={member}
                                        currentUser={user}
                                        onRemove={handleRemoveMember}
                                        onChangeRole={handleChangeRole}
                                    />
                                ))}
                            </div>
                        )}
                    </Section>

                    {/* Pending Invites */}
                    <Section title="Pending Invites" icon={<Mail size={18} />}>
                        {loading ? (
                            <div className="p-8 text-center text-soft-violet animate-pulse">Loading invites...</div>
                        ) : invites.length === 0 ? (
                            <div className="p-8 text-center text-soft-violet">No pending invites.</div>
                        ) : (
                            <div className="divide-y divide-overlay/5">
                                {invites.map(invite => (
                                    <InviteRow
                                        key={invite.id}
                                        invite={invite}
                                        onCopy={handleCopyLink}
                                        onRevoke={handleRevokeInvite}
                                    />
                                ))}
                            </div>
                        )}
                    </Section>

                    <OrgControls role={user.role} />
                </div>

                {/* Sidebar Area */}
                <div className="space-y-6">
                    {/* Invite Form */}
                    <div className="theme-surface bg-slate rounded-2xl border border-overlay/5 p-5 shadow-lg relative overflow-hidden">
                        {/* Decorative Background */}
                        <div className="absolute top-0 right-0 w-32 h-32 bg-royal-amethyst/10 rounded-full blur-[40px] pointer-events-none -translate-y-1/2 translate-x-1/4"></div>

                        <div className="flex items-center gap-2 mb-4 text-mist font-semibold">
                            <UserPlus size={18} className="text-royal-amethyst" />
                            <h3>Invite New Member</h3>
                        </div>

                        <p className="text-xs text-soft-violet mb-4 leading-relaxed">
                            Connecttr doesn't email invites. Create a link, send it yourself, and they join by signing in
                            with the Google account for that address. Links last 7 days.
                        </p>

                        {shared && (
                            <div role="status" className="mb-4 p-3 rounded-lg border border-overlay/10 bg-ink/50">
                                <p className="text-xs text-mist mb-2">
                                    {shared.copied ? 'Copied. Send this link to ' : 'Copy this link and send it to '}
                                    <strong className="break-all">{shared.email}</strong>
                                </p>
                                <input readOnly value={shared.link} aria-label="Invite link" onFocus={e => e.target.select()}
                                    className="w-full bg-ink border border-overlay/10 rounded px-2 py-1.5 text-xs text-mist" />
                            </div>
                        )}

                        <form onSubmit={handleSendInvite} className="space-y-4 relative z-10">
                            <div>
                                <label className="block text-xs font-medium text-soft-violet mb-1">Email Address</label>
                                <input
                                    type="email"
                                    placeholder="colleague@company.com"
                                    value={inviteEmail}
                                    onChange={(e) => setInviteEmail(e.target.value)}
                                    className="w-full bg-ink/50 border border-overlay/10 rounded-lg px-3 py-2 text-mist text-sm placeholder:text-overlay/20 focus:outline-none focus:border-royal-amethyst/50 focus:ring-1 focus:ring-royal-amethyst/50 transition-all"
                                    required
                                />
                            </div>

                            <div>
                                <label className="block text-xs font-medium text-soft-violet mb-1">Role</label>
                                <select
                                    value={inviteRole}
                                    onChange={(e) => setInviteRole(e.target.value)}
                                    className="w-full bg-ink/50 border border-overlay/10 rounded-lg px-3 py-2 text-mist text-sm focus:outline-none focus:border-royal-amethyst/50 focus:ring-1 focus:ring-royal-amethyst/50 transition-all appearance-none"
                                >
                                    <option value="member">Member</option>
                                    <option value="admin">Admin</option>
                                    {/* Only owners can invite other owners (or technically transfer ownership), but we keep simple here */}
                                </select>
                            </div>

                            <button
                                type="submit"
                                disabled={inviting || !inviteEmail}
                                className="w-full flex items-center justify-center gap-2 bg-royal-amethyst hover:bg-royal-amethyst/80 text-on-primary font-medium py-2 rounded-lg transition-all disabled:opacity-50 disabled:cursor-not-allowed"
                            >
                                {inviting ? (
                                    <span className="animate-pulse">Creating…</span>
                                ) : (
                                    <>
                                        <Link2 size={16} />
                                        <span>Create invite link</span>
                                    </>
                                )}
                            </button>
                        </form>
                    </div>

                    {/* Info Card */}
                    <div className="theme-surface bg-overlay/5 border border-overlay/5 rounded-2xl p-5 text-sm text-soft-violet">
                        <h4 className="font-semibold text-mist flex items-center gap-2 mb-2">
                            <ShieldAlert size={16} className="text-amber-400" />
                            Role Permissions
                        </h4>
                        <ul className="space-y-2 list-inside list-disc pl-1">
                            <li><strong>Members</strong> can run campaigns and view analytics.</li>
                            <li><strong>Admins</strong> can invite peers and manage settings.</li>
                            <li><strong>Owners</strong> govern billing, domains, and transfer ownership.</li>
                        </ul>
                    </div>
                </div>

            </div>
        </div>
    );
}

// --- Subcomponents ---

const Section = ({ title, icon, children }) => (
    <div className="theme-surface bg-slate rounded-2xl border border-overlay/5 overflow-hidden shadow-lg">
        <div className="px-5 py-4 border-b border-overlay/5 flex items-center gap-2 bg-overlay/[0.02]">
            <div className="text-soft-violet">{icon}</div>
            <h3 className="font-bold text-mist tracking-wide">{title}</h3>
        </div>
        <div className="p-0">
            {children}
        </div>
    </div>
);

const MemberRow = ({ member, currentUser, onRemove, onChangeRole }) => {
    const isSelf = member.id === currentUser.id;
    const canManageRole = currentUser.role === 'owner' && !isSelf;
    const canRemove = (currentUser.role === 'owner' || currentUser.role === 'admin') && !isSelf && member.role !== 'owner';

    return (
        <div className="flex items-center justify-between p-5 hover:bg-overlay/[0.02] transition-colors">
            <div className="flex items-center gap-4">
                {/* Avatar */}
                <div className="w-10 h-10 rounded-full bg-midnight-plum shrink-0 flex items-center justify-center border border-overlay/10 overflow-hidden">
                    {member.picture ? (
                        <img src={member.picture} alt={member.name} className="w-full h-full object-cover" />
                    ) : (
                        <span className="text-mist font-bold">{member.name?.charAt(0).toUpperCase() || member.email.charAt(0).toUpperCase()}</span>
                    )}
                </div>

                <div>
                    <div className="flex items-center gap-2">
                        <p className="font-medium text-mist">{member.name || 'Unknown User'}</p>
                        {isSelf && <span className="text-[10px] bg-overlay/10 text-mist/70 px-2 py-0.5 rounded-full font-semibold uppercase tracking-wider">You</span>}
                        {member.role === 'owner' && <span className="text-[10px] bg-amber-500/10 text-amber-500 px-2 py-0.5 rounded-full font-semibold uppercase tracking-wider">Owner</span>}
                    </div>
                    <p className="text-sm text-soft-violet">{member.email}</p>
                </div>
            </div>

            <div className="flex items-center gap-3">
                {canManageRole ? (
                    <select
                        value={member.role}
                        onChange={(e) => onChangeRole(member.id, e.target.value)}
                        className="bg-ink/50 border border-overlay/10 rounded-lg px-2 py-1 text-xs text-soft-violet focus:outline-none focus:border-royal-amethyst/50 transition-all cursor-pointer"
                    >
                        <option value="member">Member</option>
                        <option value="admin">Admin</option>
                        <option value="owner">Transfer Ownership</option>
                    </select>
                ) : (
                    <span className="text-xs font-medium text-soft-violet capitalize px-2">{member.role}</span>
                )}

                {canRemove && (
                    <button
                        onClick={() => onRemove(member.id)}
                        className="p-1.5 text-soft-violet hover:text-rose-400 hover:bg-rose-500/10 rounded-lg transition-colors"
                        title="Remove Member"
                    >
                        <Trash2 size={16} />
                    </button>
                )}
            </div>
        </div>
    );
};

const InviteRow = ({ invite, onCopy, onRevoke }) => {
    const isExpired = new Date(invite.expires_at) < new Date();

    return (
        <div className="flex items-center justify-between p-5 hover:bg-overlay/[0.02] transition-colors group">
            <div className="flex items-center gap-4">
                <div className="w-10 h-10 rounded-full bg-overlay/5 flex items-center justify-center border border-overlay/10 text-soft-violet shrink-0">
                    <Mail size={18} />
                </div>
                <div>
                    <div className="flex items-center gap-2">
                        <p className="font-medium text-mist">{invite.email}</p>
                        <span className="text-[10px] bg-overlay/10 text-mist px-2 py-0.5 rounded-full font-semibold uppercase tracking-wider">
                            {invite.role}
                        </span>
                        {isExpired && (
                            <span className="text-[10px] bg-rose-500/10 text-rose-400 px-2 py-0.5 rounded-full font-semibold uppercase tracking-wider">
                                Expired
                            </span>
                        )}
                    </div>
                    <p className="text-xs text-soft-violet mt-1">
                        Invited • Expires: {new Date(invite.expires_at).toLocaleDateString()}
                    </p>
                </div>
            </div>

            <div className="flex items-center gap-2 ">
                <button
                    onClick={() => onCopy(invite)}
                    aria-label={`Copy invite link for ${invite.email}`}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-royal-amethyst hover:bg-royal-amethyst/10 rounded-lg transition-colors"
                >
                    <Copy size={14} />
                    Copy link
                </button>
                <button
                    onClick={() => onRevoke(invite.id)}
                    className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-rose-400 hover:bg-rose-500/10 rounded-lg transition-colors"
                >
                    <X size={14} />
                    Revoke
                </button>
            </div>
        </div>
    );
};
