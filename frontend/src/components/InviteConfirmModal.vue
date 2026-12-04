<template>
  <transition name="fade">
    <div v-if="isOpen" class="invite-modal-backdrop" @click="handleBackdropClick">
      <transition name="slide-up" appear>
        <div v-if="isOpen" class="ks-modal-card invite-confirm-card" role="dialog" aria-modal="true" @click.stop>
          <!-- LOADING PREVIEW STATE -->
          <div v-if="phase === 'loading'" class="invite-state-block">
            <div class="invite-icon-circle invite-icon-circle--info">
              <span class="invite-spinner" aria-hidden="true"></span>
            </div>
            <h2 class="invite-title">Einladung wird geprüft</h2>
            <p class="invite-desc">Informationen zur eingeladenen Einkaufsliste werden abgerufen…</p>
            <div class="invite-actions">
              <button type="button" class="ks-btn-pill-secondary invite-btn" @click="closeModal">
                Abbrechen
              </button>
            </div>
          </div>

          <!-- FETCH ERROR STATE -->
          <div v-else-if="phase === 'error'" class="invite-state-block">
            <div class="invite-icon-circle invite-icon-circle--warn">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true">
                <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/>
              </svg>
            </div>
            <h2 class="invite-title">Verbindungsfehler</h2>
            <p class="invite-desc">{{ errorMessage || 'Einladung konnte nicht geladen werden.' }}</p>
            <div class="invite-actions">
              <button type="button" class="ks-btn-pill-secondary invite-btn" @click="closeModal">
                Schließen
              </button>
              <button type="button" class="ks-btn-pill-primary invite-btn" @click="loadInvitePreview">
                Erneut prüfen
              </button>
            </div>
          </div>

          <!-- INVALID / EXPIRED STATE -->
          <div v-else-if="preview?.status === 'invalid'" class="invite-state-block">
            <div class="invite-icon-circle invite-icon-circle--warn">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true">
                <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-2h2v2zm0-4h-2V7h2v6z"/>
              </svg>
            </div>
            <h2 class="invite-title">Ungültiger Einladungslink</h2>
            <p class="invite-desc">Dieser Einladungslink ist ungültig oder abgelaufen.</p>
            <div class="invite-actions">
              <button type="button" class="ks-btn-pill-primary invite-btn" @click="closeModal">
                Schließen
              </button>
            </div>
          </div>

          <!-- ALREADY MEMBER STATE -->
          <div v-else-if="preview?.status === 'already_member'" class="invite-state-block">
            <div class="invite-icon-circle invite-icon-circle--success">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true">
                <path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/>
              </svg>
            </div>
            <h2 class="invite-title">Bereits Mitglied</h2>
            <div v-if="preview?.list_name" class="invite-target-pill">
              <StoreLogo :name="preview.list_name" :size="32" />
              <div class="invite-target-meta">
                <span class="invite-target-name">{{ preview.list_name }}</span>
                <span v-if="preview.owner_name" class="invite-target-owner">von {{ preview.owner_name }}</span>
              </div>
            </div>
            <p class="invite-desc">
              Du bist bereits Mitglied der Liste „{{ preview?.list_name }}“.
            </p>
            <div class="invite-actions">
              <button type="button" class="ks-btn-pill-secondary invite-btn" @click="closeModal">
                Schließen
              </button>
              <button type="button" class="ks-btn-pill-primary invite-btn" @click="openTargetList">
                Liste öffnen
              </button>
            </div>
          </div>

          <!-- ALREADY PENDING APPROVAL STATE -->
          <div v-else-if="preview?.status === 'pending_approval' && phase !== 'submitted'" class="invite-state-block">
            <div class="invite-icon-circle invite-icon-circle--info">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true">
                <path d="M12 2a10 10 0 1 0 10 10A10 10 0 0 0 12 2zm1 11h-4v-2h2V6h2z"/>
              </svg>
            </div>
            <h2 class="invite-title">Anfrage offen</h2>
            <div v-if="preview?.list_name" class="invite-target-pill">
              <StoreLogo :name="preview.list_name" :size="32" />
              <div class="invite-target-meta">
                <span class="invite-target-name">{{ preview.list_name }}</span>
                <span v-if="preview.owner_name" class="invite-target-owner">von {{ preview.owner_name }}</span>
              </div>
            </div>
            <p class="invite-desc">
              Deine Beitrittsanfrage für „{{ preview?.list_name }}“ wartet bereits auf Freigabe durch den Ersteller.
            </p>
            <div class="invite-actions">
              <button type="button" class="ks-btn-pill-primary invite-btn" @click="closeModal">
                Zu meinen Listen
              </button>
            </div>
          </div>

          <!-- STEP 2: REQUEST SUBMITTED CONFIRMATION -->
          <div v-else-if="phase === 'submitted'" class="invite-state-block">
            <div class="invite-icon-circle invite-icon-circle--success">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true">
                <path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/>
              </svg>
            </div>
            <h2 class="invite-title">Anfrage gesendet</h2>
            <p class="invite-desc">
              Deine Beitrittsanfrage für „{{ preview?.list_name }}“ wurde übermittelt. Sobald der Ersteller sie freigibt, erscheint die Liste automatisch unter „Meine Listen“.
            </p>
            <div class="invite-actions">
              <button type="button" class="ks-btn-pill-primary invite-btn" @click="closeModal">
                Zu meinen Listen
              </button>
            </div>
          </div>

          <!-- STEP 1: INVITATION PREVIEW & EXPLICIT JOIN CONFIRMATION -->
          <div v-else class="invite-state-block">
            <div class="invite-icon-circle invite-icon-circle--info">
              <svg viewBox="0 0 24 24" width="24" height="24" fill="currentColor" aria-hidden="true">
                <path d="M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5c-1.66 0-3 1.34-3 3s1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5C6.34 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z"/>
              </svg>
            </div>
            <h2 class="invite-title">Einladung zur Einkaufsliste</h2>

            <div v-if="preview?.list_name" class="invite-target-pill">
              <StoreLogo :name="preview.list_name" :size="36" />
              <div class="invite-target-meta">
                <span class="invite-target-name">{{ preview.list_name }}</span>
                <span v-if="preview.owner_name" class="invite-target-owner">von {{ preview.owner_name }}</span>
              </div>
            </div>

            <div class="invite-info-box">
              <svg class="invite-info-icon" viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true">
                <path d="M11 7h2v2h-2zm0 4h2v6h-2zm1-9C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8z"/>
              </svg>
              <span>
                Um dieser Liste beizutreten, musst du zunächst eine Freigabe anfordern. Die Liste wird für dich sichtbar, sobald der Ersteller deine Anfrage bestätigt hat.
              </span>
            </div>

            <div v-if="errorMessage" class="invite-error-box">
              {{ errorMessage }}
            </div>

            <div v-if="!isOnline" class="invite-error-box">
              Du bist offline. Zum Anfordern wird eine Internetverbindung benötigt.
            </div>

            <div class="invite-actions">
              <button
                type="button"
                class="ks-btn-pill-secondary invite-btn"
                :disabled="isSubmitting"
                @click="closeModal"
              >
                Abbrechen
              </button>
              <button
                type="button"
                class="ks-btn-pill-primary invite-btn"
                :disabled="isSubmitting || !isOnline"
                @click="submitJoinRequest"
              >
                {{ isSubmitting ? 'Wird angefragt...' : 'Freigabe anfordern' }}
              </button>
            </div>
          </div>
        </div>
      </transition>
    </div>
  </transition>
</template>

<script setup>
import { ref, watch } from 'vue';
import StoreLogo from './StoreLogo.vue';
import { isOnline } from '../services/syncService';
import { fetchInvitePreview, requestListJoin } from '../utils/inviteService';

const props = defineProps({
  isOpen: { type: Boolean, default: false },
  inviteCode: { type: String, default: '' }
});

const emit = defineEmits(['close', 'open-list', 'requested']);

const phase = ref('loading'); // 'loading' | 'preview' | 'submitted' | 'error'
const preview = ref(null);
const errorMessage = ref('');
const isSubmitting = ref(false);

const loadInvitePreview = async () => {
  if (!props.inviteCode) {
    preview.value = { status: 'invalid', list_name: '', owner_name: null, list_id: null };
    phase.value = 'preview';
    return;
  }

  phase.value = 'loading';
  errorMessage.value = '';
  preview.value = null;

  try {
    const token = localStorage.getItem('token');
    const data = await fetchInvitePreview(props.inviteCode, token);
    preview.value = data;
    phase.value = 'preview';
  } catch (err) {
    errorMessage.value = err?.message || 'Einladung konnte nicht geladen werden.';
    phase.value = 'error';
  }
};

watch(
  () => [props.isOpen, props.inviteCode],
  ([open, code]) => {
    if (open && code) {
      isSubmitting.value = false;
      loadInvitePreview();
    } else if (!open) {
      phase.value = 'loading';
      preview.value = null;
      errorMessage.value = '';
      isSubmitting.value = false;
    }
  },
  { immediate: true }
);

const submitJoinRequest = async () => {
  if (isSubmitting.value || !props.inviteCode) return;
  if (!isOnline.value) {
    errorMessage.value = 'Du bist offline. Zum Anfordern wird eine Internetverbindung benötigt.';
    return;
  }

  isSubmitting.value = true;
  errorMessage.value = '';

  try {
    const token = localStorage.getItem('token');
    const res = await requestListJoin(props.inviteCode, token);
    if (res?.status === 'already_member' && res?.list_id) {
      preview.value = {
        ...preview.value,
        status: 'already_member',
        list_id: res.list_id,
        list_name: res.list_name || preview.value?.list_name || ''
      };
      phase.value = 'preview';
      return;
    }
    if (res?.list_name) {
      preview.value = { ...preview.value, list_name: res.list_name };
    }
    phase.value = 'submitted';
    emit('requested', res);
  } catch (err) {
    errorMessage.value = err?.message || 'Beitrittsanfrage konnte nicht gesendet werden.';
  } finally {
    isSubmitting.value = false;
  }
};

const closeModal = () => {
  if (isSubmitting.value) return;
  emit('close');
};

const handleBackdropClick = () => {
  if (isSubmitting.value) return;
  closeModal();
};

const openTargetList = () => {
  if (preview.value?.list_id) {
    emit('open-list', preview.value.list_id);
  } else {
    closeModal();
  }
};
</script>

<style scoped>
.invite-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 210;
  background: rgba(6, 10, 19, 0.72);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}

.invite-confirm-card {
  width: min(100%, 420px);
  background: #0f172a;
  border: 1px solid rgba(148, 163, 184, 0.18);
  border-radius: 26px;
  padding: 24px 20px 20px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.65);
}

.invite-state-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 14px;
}

.invite-icon-circle {
  width: 52px;
  height: 52px;
  border-radius: 9999px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.invite-icon-circle--info {
  background: rgba(56, 189, 248, 0.14);
  color: #38bdf8;
  border: 1px solid rgba(56, 189, 248, 0.3);
}

.invite-icon-circle--success {
  background: rgba(34, 197, 94, 0.15);
  color: #4ade80;
  border: 1px solid rgba(34, 197, 94, 0.35);
}

.invite-icon-circle--warn {
  background: rgba(239, 68, 68, 0.14);
  color: #f87171;
  border: 1px solid rgba(239, 68, 68, 0.32);
}

.invite-title {
  margin: 0;
  font-size: 19px;
  font-weight: 700;
  color: #f8fafc;
}

.invite-desc {
  margin: 0;
  font-size: 14px;
  line-height: 1.5;
  color: #cbd5e1;
}

.invite-target-pill {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 16px;
  background: #131b2e;
  border: 1px solid rgba(148, 163, 184, 0.16);
  text-align: left;
}

.invite-target-meta {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.invite-target-name {
  font-size: 15px;
  font-weight: 700;
  color: #f8fafc;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.invite-target-owner {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 2px;
}

.invite-info-box {
  width: 100%;
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 14px;
  background: rgba(56, 189, 248, 0.08);
  border: 1px solid rgba(56, 189, 248, 0.24);
  color: #cbd5e1;
  font-size: 13px;
  line-height: 1.45;
  text-align: left;
}

.invite-info-icon {
  color: #38bdf8;
  flex-shrink: 0;
  margin-top: 1px;
}

.invite-error-box {
  width: 100%;
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(239, 68, 68, 0.12);
  border: 1px solid rgba(239, 68, 68, 0.32);
  color: #fca5a5;
  font-size: 13px;
  text-align: left;
}

.invite-actions {
  width: 100%;
  display: flex;
  gap: 10px;
  margin-top: 4px;
}

.invite-btn {
  flex: 1;
}

.invite-spinner {
  width: 22px;
  height: 22px;
  border: 2.5px solid rgba(56, 189, 248, 0.25);
  border-top-color: #38bdf8;
  border-radius: 50%;
  animation: invite-spin 0.8s linear infinite;
}

@keyframes invite-spin {
  to { transform: rotate(360deg); }
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.2s ease;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}

.slide-up-enter-active,
.slide-up-leave-active {
  transition: transform 0.2s cubic-bezier(0.175, 0.885, 0.32, 1.275);
}
.slide-up-enter-from,
.slide-up-leave-to {
  transform: translateY(16px) scale(0.96);
}
</style>
