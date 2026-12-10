import React, { useState } from 'react';
import {
  CheckCircle2, AlertCircle, Edit3, Check, X, ShieldCheck,
  ChevronDown, ChevronUp, Sparkles, FileText, Pill, HelpCircle,
  Stethoscope, Info, AlertTriangle, Plus, Trash2, UserCheck, RefreshCw
} from 'lucide-react';
import { verifyOCR } from '../services/api';
import { useLanguage } from '../context/LanguageContext';

function ConfidenceBadge({ confidence }) {
  const { t, tText } = useLanguage();
  if (confidence === undefined || confidence === null) return null;
  const num = typeof confidence === 'number' ? confidence : parseFloat(confidence) || 0;

  if (num >= 80) {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-semibold bg-emerald-100 text-emerald-800 px-2.5 py-0.5 rounded-full">
        <CheckCircle2 className="h-3 w-3" /> {num.toFixed(0)}% {t('term_high', 'High')}
      </span>
    );
  }
  if (num >= 60) {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] font-semibold bg-amber-100 text-amber-800 px-2.5 py-0.5 rounded-full">
        <AlertCircle className="h-3 w-3" /> {num.toFixed(0)}% Medium
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-[11px] font-semibold bg-rose-100 text-rose-800 px-2.5 py-0.5 rounded-full animate-pulse">
      <AlertCircle className="h-3 w-3" /> {num.toFixed(0)}% {t('term_low', 'Low')} ({t('pillar2_title', 'Verify')})
    </span>
  );
}

function StatusBadge({ status, statusLabel }) {
  const { t, tText } = useLanguage();
  if (status === 'normal') {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-bold text-emerald-800 bg-emerald-100 px-2.5 py-1 rounded-lg">
        {statusLabel ? tText(statusLabel) : t('status_within_range', '✓ Within reported range')}
      </span>
    );
  }
  if (status === 'high') {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-bold text-amber-900 bg-amber-100 px-2.5 py-1 rounded-lg">
        {statusLabel ? tText(statusLabel) : '⚠ ' + t('term_high', 'Above reported range')}
      </span>
    );
  }
  if (status === 'low') {
    return (
      <span className="inline-flex items-center gap-1 text-xs font-bold text-blue-900 bg-blue-100 px-2.5 py-1 rounded-lg">
        {statusLabel ? tText(statusLabel) : '⚠ ' + t('term_low', 'Below reported range')}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-700 bg-slate-100 px-2.5 py-1 rounded-lg">
      {statusLabel ? tText(statusLabel) : '? Unable to determine'}
    </span>
  );
}

function SeverityBadge({ severity }) {
  if (!severity || severity === 'Normal') {
    return (
      <span className="text-[10px] font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
        Normal
      </span>
    );
  }
  if (severity === 'Mildly Outside Range') {
    return (
      <span className="text-[10px] font-semibold text-amber-800 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
        Mildly Outside
      </span>
    );
  }
  if (severity === 'Significantly Outside Range') {
    return (
      <span className="text-[10px] font-bold text-rose-800 bg-rose-50 px-2 py-0.5 rounded border border-rose-200">
        Significantly Outside
      </span>
    );
  }
  return (
    <span className="text-[10px] text-slate-500 bg-slate-50 px-2 py-0.5 rounded border border-slate-200">
      {severity}
    </span>
  );
}

/**
 * Helper to auto-evaluate numerical values against standard reference ranges.
 */
function evaluateParamRange(valStr, rangeStr) {
  const val = parseFloat(valStr);
  if (isNaN(val) || !rangeStr) return { status: 'unknown', status_label: 'Unable to determine', severity: 'Normal' };

  // Format "13.0 - 17.0" or "70 to 100"
  const rangeMatch = rangeStr.match(/([\d\.]+)\s*(?:-|–|to)\s*([\d\.]+)/i);
  if (rangeMatch) {
    const min = parseFloat(rangeMatch[1]);
    const max = parseFloat(rangeMatch[2]);
    if (!isNaN(min) && !isNaN(max)) {
      if (val < min) {
        const diff = min - val;
        const span = max - min || 1;
        return {
          status: 'low',
          status_label: 'Below reported range',
          severity: diff > span * 0.25 ? 'Significantly Outside Range' : 'Mildly Outside Range',
        };
      }
      if (val > max) {
        const diff = val - max;
        const span = max - min || 1;
        return {
          status: 'high',
          status_label: 'Above reported range',
          severity: diff > span * 0.25 ? 'Significantly Outside Range' : 'Mildly Outside Range',
        };
      }
      return { status: 'normal', status_label: 'Within reported range', severity: 'Normal' };
    }
  }

  // Format "< 140"
  const ltMatch = rangeStr.match(/<\s*=?\s*([\d\.]+)/);
  if (ltMatch) {
    const max = parseFloat(ltMatch[1]);
    if (!isNaN(max)) {
      if (val > max) {
        return { status: 'high', status_label: 'Above reported range', severity: 'Significantly Outside Range' };
      }
      return { status: 'normal', status_label: 'Within reported range', severity: 'Normal' };
    }
  }

  // Format "> 50"
  const gtMatch = rangeStr.match(/>\s*=?\s*([\d\.]+)/);
  if (gtMatch) {
    const min = parseFloat(gtMatch[1]);
    if (!isNaN(min)) {
      if (val < min) {
        return { status: 'low', status_label: 'Below reported range', severity: 'Significantly Outside Range' };
      }
      return { status: 'normal', status_label: 'Within reported range', severity: 'Normal' };
    }
  }

  return { status: 'unknown', status_label: 'Unable to determine', severity: 'Normal' };
}

const COMMON_TEST_PRESETS = [
  { name: 'Hemoglobin (Hb)', unit: 'g/dL', range: '13.0 - 17.0' },
  { name: 'Fasting Blood Sugar (FBS)', unit: 'mg/dL', range: '70 - 100' },
  { name: 'Postprandial Sugar (PPBS)', unit: 'mg/dL', range: '< 140' },
  { name: 'HbA1c', unit: '%', range: '< 5.7' },
  { name: 'Serum Creatinine', unit: 'mg/dL', range: '0.6 - 1.2' },
  { name: 'Blood Urea', unit: 'mg/dL', range: '15 - 45' },
  { name: 'Total Cholesterol', unit: 'mg/dL', range: '< 200' },
  { name: 'Triglycerides', unit: 'mg/dL', range: '< 150' },
  { name: 'HDL Cholesterol', unit: 'mg/dL', range: '40 - 60' },
  { name: 'LDL Cholesterol', unit: 'mg/dL', range: '< 100' },
  { name: 'Total WBC Count', unit: 'cells/cumm', range: '4000 - 11000' },
  { name: 'Platelet Count', unit: 'thou/mm3', range: '150 - 450' },
  { name: 'Total Bilirubin', unit: 'mg/dL', range: '0.2 - 1.2' },
  { name: 'SGPT / ALT', unit: 'U/L', range: '7 - 56' },
  { name: 'SGOT / AST', unit: 'U/L', range: '10 - 40' },
  { name: 'Serum Sodium (Na+)', unit: 'mEq/L', range: '135 - 145' },
  { name: 'Serum Potassium (K+)', unit: 'mEq/L', range: '3.5 - 5.0' },
  { name: 'TSH (Thyroid)', unit: 'µIU/mL', range: '0.4 - 4.5' },
  { name: 'Systolic Blood Pressure', unit: 'mmHg', range: '< 120' },
  { name: 'Diastolic Blood Pressure', unit: 'mmHg', range: '< 80' },
];

export default function OCRResultPanel({
  ocrData,
  fileId,
  onVerificationComplete,
  onExplainTerm,
  onParametersChange,
}) {
  const initialParams = ocrData?.parameters || [];
  const initialPrescription = ocrData?.prescription?.medicines || [];

  const [parameters, setParameters] = useState(() =>
    initialParams.map((p, idx) => ({ ...p, uniqueId: idx }))
  );
  const [medicines, setMedicines] = useState(() =>
    initialPrescription.map((m, idx) => ({ ...m, uniqueId: idx }))
  );

  const [confirmedParamIds, setConfirmedParamIds] = useState(new Set());
  const [filterTab, setFilterTab] = useState('all'); // 'all' | 'attention' | 'normal'
  const [showRaw, setShowRaw] = useState(false);
  const [savingVerify, setSavingVerify] = useState(false);
  const [verifiedSuccess, setVerifiedSuccess] = useState(false);
  const [feedbackMessage, setFeedbackMessage] = useState(null);

  // Parameter Modal States (Manual Add / Edit)
  const [isParamModalOpen, setIsParamModalOpen] = useState(false);
  const [editingParamUniqueId, setEditingParamUniqueId] = useState(null);
  const [paramForm, setParamForm] = useState({
    test_name: '',
    result_value: '',
    unit: 'mg/dL',
    reference_range: '',
    status: 'normal',
    severity: 'Normal',
    notes: '',
  });

  // Medication Modal States (Manual Add / Edit)
  const [isMedModalOpen, setIsMedModalOpen] = useState(false);
  const [editingMedUniqueId, setEditingMedUniqueId] = useState(null);
  const [medForm, setMedForm] = useState({
    medicine_name: '',
    dosage: '',
    frequency: '1-0-1 (Twice Daily)',
    duration: '5 days',
    instructions: 'After meals',
    warning: '',
  });

  if (!ocrData) return null;

  const rawText = ocrData.raw_text || '';
  const isPrescriptionDoc =
    ocrData.document_category === 'Doctor Prescription' ||
    ocrData.document_type?.toLowerCase().includes('prescription');

  const showNotification = (msg) => {
    setFeedbackMessage(msg);
    setTimeout(() => setFeedbackMessage(null), 4000);
  };

  // --- PARAMETER MODAL HANDLERS ---
  const handleOpenAddParamModal = () => {
    setEditingParamUniqueId(null);
    setParamForm({
      test_name: '',
      result_value: '',
      unit: 'mg/dL',
      reference_range: '',
      status: 'normal',
      severity: 'Normal',
      notes: '',
    });
    setIsParamModalOpen(true);
  };

  const handleOpenEditParamModal = (item) => {
    setEditingParamUniqueId(item.uniqueId);
    setParamForm({
      test_name: item.test_name || '',
      result_value: item.result_value || '',
      unit: item.unit || 'mg/dL',
      reference_range: item.reference_range || '',
      status: item.status || 'normal',
      severity: item.severity || 'Normal',
      notes: item.notes || '',
    });
    setIsParamModalOpen(true);
  };

  const handleApplyPreset = (preset) => {
    const nextForm = {
      ...paramForm,
      test_name: preset.name,
      unit: preset.unit,
      reference_range: preset.range,
    };
    if (nextForm.result_value && nextForm.reference_range) {
      const evalRes = evaluateParamRange(nextForm.result_value, nextForm.reference_range);
      if (evalRes.status !== 'unknown') {
        nextForm.status = evalRes.status;
        nextForm.severity = evalRes.severity;
      }
    }
    setParamForm(nextForm);
  };

  const handleParamFormChange = (field, val) => {
    const nextForm = { ...paramForm, [field]: val };
    if (field === 'result_value' || field === 'reference_range') {
      const v = field === 'result_value' ? val : paramForm.result_value;
      const r = field === 'reference_range' ? val : paramForm.reference_range;
      if (v && r) {
        const evalRes = evaluateParamRange(v, r);
        if (evalRes.status !== 'unknown') {
          nextForm.status = evalRes.status;
          nextForm.severity = evalRes.severity;
        }
      }
    }
    setParamForm(nextForm);
  };

  const handleSaveParamModal = (e) => {
    e.preventDefault();
    if (!paramForm.test_name.trim() || !paramForm.result_value.trim()) return;

    const num = parseFloat(paramForm.result_value);
    const itemData = {
      test_name: paramForm.test_name.trim(),
      result_value: paramForm.result_value.trim(),
      result_num: !isNaN(num) ? num : null,
      unit: paramForm.unit.trim(),
      reference_range: paramForm.reference_range.trim(),
      status: paramForm.status,
      status_label:
        paramForm.status === 'normal'
          ? 'Within reported range'
          : paramForm.status === 'high'
          ? 'Above reported range'
          : paramForm.status === 'low'
          ? 'Below reported range'
          : 'Unable to determine',
      severity: paramForm.severity,
      confidence: 100,
      manually_entered: editingParamUniqueId === null,
      manually_edited: editingParamUniqueId !== null,
      is_doctor_verified: true,
      needs_verification: false,
      notes: paramForm.notes.trim() || null,
    };

    let updated;
    if (editingParamUniqueId !== null) {
      updated = parameters.map((p) =>
        p.uniqueId === editingParamUniqueId ? { ...p, ...itemData, uniqueId: p.uniqueId } : p
      );
      setConfirmedParamIds((prev) => new Set(prev).add(editingParamUniqueId));
      showNotification(`✓ Parameter "${itemData.test_name}" successfully updated.`);
    } else {
      const newId = Date.now();
      const newItem = { ...itemData, uniqueId: newId };
      updated = [newItem, ...parameters];
      setConfirmedParamIds((prev) => new Set(prev).add(newId));
      showNotification(`✓ Parameter "${itemData.test_name}" successfully added.`);
    }

    setParameters(updated);
    if (onParametersChange) onParametersChange(updated);
    setIsParamModalOpen(false);
    setEditingParamUniqueId(null);
  };

  const handleDeleteParam = (uniqueId, name) => {
    const updated = parameters.filter((p) => p.uniqueId !== uniqueId);
    setParameters(updated);
    if (onParametersChange) onParametersChange(updated);
    showNotification(`Removed parameter "${name || 'item'}".`);
  };

  const handleConfirmParam = (idx) => {
    setConfirmedParamIds((prev) => new Set(prev).add(idx));
    showNotification('✓ Measurement confirmed as accurate.');
  };

  // --- MEDICATION MODAL HANDLERS ---
  const handleOpenAddMedModal = () => {
    setEditingMedUniqueId(null);
    setMedForm({
      medicine_name: '',
      dosage: '',
      frequency: '1-0-1 (Twice Daily)',
      duration: '5 days',
      instructions: 'After meals',
      warning: '',
    });
    setIsMedModalOpen(true);
  };

  const handleOpenEditMedModal = (med) => {
    setEditingMedUniqueId(med.uniqueId);
    setMedForm({
      medicine_name: med.medicine_name || '',
      dosage: med.dosage || '',
      frequency: med.frequency || '',
      duration: med.duration || '',
      instructions: med.instructions || '',
      warning: med.warning || '',
    });
    setIsMedModalOpen(true);
  };

  const handleSaveMedModal = (e) => {
    e.preventDefault();
    if (!medForm.medicine_name.trim()) return;

    const medData = {
      medicine_name: medForm.medicine_name.trim(),
      dosage: medForm.dosage.trim(),
      frequency: medForm.frequency.trim(),
      duration: medForm.duration.trim(),
      instructions: medForm.instructions.trim(),
      warning: medForm.warning.trim() || null,
      confidence: 100,
      manually_entered: true,
    };

    let updated;
    if (editingMedUniqueId !== null) {
      updated = medicines.map((m) =>
        m.uniqueId === editingMedUniqueId ? { ...m, ...medData, uniqueId: m.uniqueId } : m
      );
      showNotification(`✓ Medication "${medData.medicine_name}" updated.`);
    } else {
      const newId = Date.now();
      updated = [{ ...medData, uniqueId: newId }, ...medicines];
      showNotification(`✓ Medication "${medData.medicine_name}" added.`);
    }

    setMedicines(updated);
    setIsMedModalOpen(false);
    setEditingMedUniqueId(null);
  };

  const handleDeleteMed = (uniqueId, name) => {
    setMedicines(medicines.filter((m) => m.uniqueId !== uniqueId));
    showNotification(`Removed medication "${name || 'item'}".`);
  };

  const handleSaveVerification = async () => {
    setSavingVerify(true);
    try {
      const payloadToSave = isPrescriptionDoc ? medicines : parameters;
      await verifyOCR(fileId, payloadToSave);
      setVerifiedSuccess(true);
      if (onVerificationComplete) {
        onVerificationComplete(payloadToSave);
      }
      showNotification('✓ Verified report parameters saved successfully.');
    } catch (err) {
      console.error('Failed to save verification:', err);
    } finally {
      setSavingVerify(false);
    }
  };

  // Filter parameters
  const filteredParams = parameters.filter((p) => {
    if (filterTab === 'attention') return p.status === 'high' || p.status === 'low';
    if (filterTab === 'normal') return p.status === 'normal';
    return true;
  });

  return (
    <div className="space-y-6">
      {/* Toast Feedback Banner */}
      {feedbackMessage && (
        <div className="bg-teal-50 border border-teal-300 text-teal-900 px-4 py-3 rounded-2xl text-xs sm:text-sm font-bold flex items-center justify-between shadow-xs animate-in fade-in-50">
          <span>{feedbackMessage}</span>
          <button onClick={() => setFeedbackMessage(null)} className="text-teal-600 hover:text-teal-900">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Human in control verification banner */}
      <div className="bg-gradient-to-r from-teal-900 to-slate-900 text-white rounded-3xl p-5 sm:p-6 shadow-md flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3.5">
          <div className="bg-teal-500/20 border border-teal-400/40 p-2.5 rounded-2xl">
            <ShieldCheck className="h-7 w-7 text-teal-300" />
          </div>
          <div>
            <h3 className="font-extrabold text-base sm:text-lg text-white">
              Human-in-the-Loop Verification & Correction
            </h3>
            <p className="text-xs text-teal-100/90 mt-0.5">
              "AI assists the user; the human or doctor remains in control." Inspect, confirm, edit, or manually add missing parameters.
            </p>
          </div>
        </div>
        <div className="bg-slate-800/90 border border-slate-700 px-4 py-2 rounded-xl text-xs font-semibold text-slate-200">
          Document Quality: <span className="text-teal-400 font-black">{ocrData.confidence_scores?.overall || 85}%</span>
        </div>
      </div>

      {/* PRESCRIPTION VIEW (when document is a prescription) */}
      {isPrescriptionDoc ? (
        <div className="bg-white border border-slate-200 rounded-3xl p-6 sm:p-8 shadow-xs space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 pb-4">
            <div>
              <span className="text-[10px] font-extrabold uppercase tracking-wider text-teal-700 bg-teal-50 border border-teal-200 px-2 py-0.5 rounded-md">
                Doctor Prescription Analysis
              </span>
              <h4 className="text-lg font-black text-slate-900 mt-1">
                Extracted Prescribed Medications ({medicines.length})
              </h4>
            </div>
            <div className="flex items-center gap-3">
              <span className="text-xs text-slate-500 font-medium">
                Doctor: <span className="font-bold text-slate-800">{ocrData.prescription?.doctor_name || 'Clinician'}</span>
              </span>
              <button
                type="button"
                onClick={handleOpenAddMedModal}
                className="px-3.5 py-1.5 bg-teal-600 hover:bg-teal-700 text-white font-bold rounded-xl text-xs flex items-center gap-1.5 shadow-2xs transition-colors"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Add Medication</span>
              </button>
            </div>
          </div>

          {medicines.length === 0 ? (
            <div className="text-center py-10 text-slate-400 text-sm space-y-3">
              <Pill className="h-10 w-10 mx-auto text-slate-300" />
              <div>
                <p className="font-bold text-slate-700">No standard medication names clearly identified.</p>
                <p className="text-xs text-slate-500 mt-0.5">You can manually type and add medications from your prescription order.</p>
              </div>
              <button
                type="button"
                onClick={handleOpenAddMedModal}
                className="px-4 py-2 bg-teal-600 hover:bg-teal-700 text-white font-bold rounded-xl text-xs inline-flex items-center gap-1.5 shadow-xs"
              >
                <Plus className="h-3.5 w-3.5" /> Add Medication Manually
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {medicines.map((med, idx) => (
                <div
                  key={med.uniqueId || idx}
                  className="bg-slate-50/80 border border-slate-200 rounded-2xl p-4.5 space-y-3 hover:border-teal-300 transition-all relative group"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <div className="p-2 bg-teal-100 text-teal-800 rounded-xl">
                        <Pill className="h-4 w-4" />
                      </div>
                      <div>
                        <h5 className="font-extrabold text-slate-900 text-base">
                          {typeof med.medicine_name === 'string' ? med.medicine_name.replace(/\*+/g, '').trim() : med.medicine_name}
                        </h5>
                        <span className="text-xs text-teal-700 font-bold">
                          {med.dosage}
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <ConfidenceBadge confidence={med.confidence} />
                      <button
                        type="button"
                        onClick={() => handleOpenEditMedModal(med)}
                        className="p-1 text-slate-400 hover:text-teal-700 hover:bg-teal-50 rounded-lg transition-colors"
                        title="Edit medication"
                      >
                        <Edit3 className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeleteMed(med.uniqueId, med.medicine_name)}
                        className="p-1 text-slate-400 hover:text-rose-600 hover:bg-rose-50 rounded-lg transition-colors"
                        title="Delete medication"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-xs bg-white p-3 rounded-xl border border-slate-100">
                    <div>
                      <span className="text-slate-400 block text-[10px] uppercase font-semibold">Frequency</span>
                      <span className="font-bold text-slate-800">{med.frequency}</span>
                    </div>
                    <div>
                      <span className="text-slate-400 block text-[10px] uppercase font-semibold">Duration</span>
                      <span className="font-bold text-slate-800">{med.duration}</span>
                    </div>
                    <div className="col-span-2 pt-1 border-t border-slate-100">
                      <span className="text-slate-400 block text-[10px] uppercase font-semibold">Instructions</span>
                      <span className="font-medium text-slate-700">{med.instructions}</span>
                    </div>
                  </div>

                  {med.warning && (
                    <div className="bg-amber-50 border border-amber-200 rounded-xl p-2.5 text-[11px] text-amber-900 flex items-start gap-2">
                      <AlertTriangle className="h-3.5 w-3.5 text-amber-600 flex-shrink-0 mt-0.5" />
                      <span>{med.warning}</span>
                    </div>
                  )}

                  {onExplainTerm && (
                    <button
                      type="button"
                      onClick={() => onExplainTerm(med.medicine_name)}
                      className="text-[11px] font-semibold text-teal-700 hover:text-teal-900 flex items-center gap-1"
                    >
                      <HelpCircle className="h-3.5 w-3.5" />
                      <span>What does this medicine do?</span>
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        /* LABORATORY PARAMETERS TABLE */
        <div className="bg-white border border-slate-200 rounded-3xl shadow-xs overflow-hidden">
          {/* Table Header with Filter Tabs & Manual Add Button */}
          <div className="px-6 py-5 border-b border-slate-200 bg-slate-50/80 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <h4 className="font-extrabold text-slate-900 text-base sm:text-lg">
                Extracted Medical Parameters & Reference Ranges
              </h4>
              <p className="text-xs text-slate-500 mt-0.5">
                Compare numerical results against the printed laboratory reference range.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Filter Tabs */}
              <div className="flex items-center gap-1.5 bg-white border border-slate-200 p-1 rounded-xl shadow-2xs">
                <button
                  type="button"
                  onClick={() => setFilterTab('all')}
                  className={`px-3 py-1 rounded-lg text-xs font-bold transition-colors ${
                    filterTab === 'all'
                      ? 'bg-slate-900 text-white'
                      : 'text-slate-600 hover:text-slate-900'
                  }`}
                >
                  All ({parameters.length})
                </button>
                <button
                  type="button"
                  onClick={() => setFilterTab('attention')}
                  className={`px-3 py-1 rounded-lg text-xs font-bold transition-colors ${
                    filterTab === 'attention'
                      ? 'bg-amber-500 text-white'
                      : 'text-slate-600 hover:text-amber-700'
                  }`}
                >
                  Outside Range (
                  {parameters.filter((p) => p.status === 'high' || p.status === 'low').length}
                  )
                </button>
                <button
                  type="button"
                  onClick={() => setFilterTab('normal')}
                  className={`px-3 py-1 rounded-lg text-xs font-bold transition-colors ${
                    filterTab === 'normal'
                      ? 'bg-emerald-600 text-white'
                      : 'text-slate-600 hover:text-emerald-700'
                  }`}
                >
                  Within Range ({parameters.filter((p) => p.status === 'normal').length})
                </button>
              </div>

              {/* Add Parameter Button */}
              <button
                type="button"
                onClick={handleOpenAddParamModal}
                className="px-3.5 py-1.5 bg-teal-600 hover:bg-teal-700 text-white font-bold rounded-xl text-xs flex items-center gap-1.5 shadow-2xs transition-colors"
                title="Manually type or correct missing parameters from your printed report"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>Add Parameter</span>
              </button>
            </div>
          </div>

          {filteredParams.length === 0 ? (
            <div className="p-12 text-center text-slate-400 space-y-4">
              <AlertCircle className="h-12 w-12 mx-auto text-slate-300" />
              <div className="space-y-1">
                <p className="font-bold text-base text-slate-700">No parameters matching filter.</p>
                <p className="text-xs text-slate-500 max-w-md mx-auto leading-relaxed">
                  {parameters.length === 0
                    ? "No medical parameters were automatically extracted. If anything is not clear, a human or doctor can manually type and correct test values from the printed report below."
                    : "Select 'All' to view all extracted measurements, or click below to manually add a parameter."}
                </p>
              </div>
              <button
                type="button"
                onClick={handleOpenAddParamModal}
                className="px-5 py-2.5 bg-teal-600 hover:bg-teal-700 text-white font-bold rounded-xl shadow-xs text-xs sm:text-sm inline-flex items-center gap-2 transition-all"
              >
                <Plus className="h-4 w-4" /> Add Medical Parameter Manually
              </button>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs sm:text-sm">
                <thead>
                  <tr className="bg-slate-100/90 text-slate-600 text-[11px] font-extrabold uppercase tracking-wider border-b border-slate-200">
                    <th className="py-3.5 px-4">Test Parameter</th>
                    <th className="py-3.5 px-4">Observed Result</th>
                    <th className="py-3.5 px-4">Report Reference Range</th>
                    <th className="py-3.5 px-4">Evaluation Status</th>
                    <th className="py-3.5 px-4">Severity Level</th>
                    <th className="py-3.5 px-4">OCR Confidence</th>
                    <th className="py-3.5 px-4 text-right">Human / Doctor Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredParams.map((item, idx) => {
                    const isConfirmed = confirmedParamIds.has(item.uniqueId);
                    const isLowConf = item.confidence < 70;
                    const isOutside = item.status === 'high' || item.status === 'low';

                    return (
                      <tr
                        key={item.uniqueId || idx}
                        className={`transition-colors ${
                          isOutside
                            ? 'bg-amber-50/40 hover:bg-amber-50/70'
                            : isLowConf && !isConfirmed
                            ? 'bg-rose-50/40 hover:bg-rose-50/70'
                            : 'hover:bg-slate-50/80'
                        }`}
                      >
                        {/* Test Parameter & "What does this mean?" */}
                        <td className="py-4 px-4 font-bold text-slate-900">
                          <div>
                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className="text-slate-900">{item.test_name}</span>
                              {item.manually_entered && (
                                <span className="text-[9px] font-bold text-teal-800 bg-teal-50 border border-teal-200 px-1.5 py-0.5 rounded">
                                  👤 Manually Added
                                </span>
                              )}
                              {item.manually_edited && (
                                <span className="text-[9px] font-bold text-amber-800 bg-amber-50 border border-amber-200 px-1.5 py-0.5 rounded">
                                  ✏️ Manually Corrected
                                </span>
                              )}
                            </div>
                            {onExplainTerm && (
                              <button
                                type="button"
                                onClick={() => onExplainTerm(item.test_name)}
                                className="text-[11px] font-semibold text-teal-700 hover:text-teal-900 inline-flex items-center gap-1 mt-0.5"
                              >
                                <HelpCircle className="h-3 w-3" /> What does this mean?
                              </button>
                            )}
                          </div>
                        </td>

                        {/* Result Value */}
                        <td className="py-4 px-4 font-mono font-bold text-slate-900">
                          <div>
                            <span className="text-sm">
                              {item.result_value}{' '}
                              <span className="text-slate-500 text-xs font-normal font-sans">
                                {item.unit}
                              </span>
                            </span>
                            {isLowConf && !isConfirmed && (
                              <p className="text-[10px] text-amber-700 mt-0.5">
                                ⚠ Low confidence — please verify.
                              </p>
                            )}
                          </div>
                        </td>

                        {/* Reference Range */}
                        <td className="py-4 px-4 font-mono text-slate-600 text-xs">
                          {item.reference_range ? `${item.reference_range} ${item.unit}` : '—'}
                        </td>

                        {/* Status Badge */}
                        <td className="py-4 px-4">
                          <StatusBadge status={item.status} statusLabel={item.status_label} />
                        </td>

                        {/* Severity Level */}
                        <td className="py-4 px-4">
                          <SeverityBadge severity={item.severity} />
                        </td>

                        {/* Confidence */}
                        <td className="py-4 px-4">
                          <ConfidenceBadge confidence={item.confidence} />
                        </td>

                        {/* Action Buttons (Confirm / Edit / Delete) */}
                        <td className="py-4 px-4 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            {isConfirmed ? (
                              <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-700 bg-emerald-50 border border-emerald-200 px-2.5 py-1 rounded-lg">
                                <CheckCircle2 className="h-3 w-3" /> Confirmed
                              </span>
                            ) : (
                              <button
                                type="button"
                                onClick={() => handleConfirmParam(item.uniqueId)}
                                className="px-2.5 py-1 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-[11px] font-bold border border-emerald-200 rounded-lg transition-colors flex items-center gap-1"
                                title="Confirm measurement"
                              >
                                <Check className="h-3 w-3" /> Confirm
                              </button>
                            )}

                            <button
                              type="button"
                              onClick={() => handleOpenEditParamModal(item)}
                              className="px-2.5 py-1 bg-slate-100 hover:bg-teal-50 text-slate-700 hover:text-teal-800 text-[11px] font-bold border border-slate-200 rounded-lg transition-colors flex items-center gap-1"
                              title="Edit test name, value, unit, reference range, or evaluation"
                            >
                              <Edit3 className="h-3 w-3" /> Edit
                            </button>

                            <button
                              type="button"
                              onClick={() => handleDeleteParam(item.uniqueId, item.test_name)}
                              className="p-1 text-slate-400 hover:text-rose-600 hover:bg-rose-50 rounded-lg transition-colors"
                              title="Delete this parameter"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Raw Text Collapsible Drawer */}
      {rawText && (
        <div className="bg-white border border-slate-200 rounded-2xl overflow-hidden shadow-xs">
          <button
            type="button"
            onClick={() => setShowRaw(!showRaw)}
            className="w-full px-5 py-3.5 flex items-center justify-between text-slate-700 hover:bg-slate-50 font-semibold text-xs sm:text-sm"
          >
            <div className="flex items-center gap-2">
              <FileText className="h-4 w-4 text-slate-400" />
              <span>Inspect Raw OCR Text Output</span>
            </div>
            {showRaw ? <ChevronUp className="h-4 w-4 text-slate-400" /> : <ChevronDown className="h-4 w-4 text-slate-400" />}
          </button>
          {showRaw && (
            <div className="p-4 bg-slate-950 text-slate-200 font-mono text-xs border-t border-slate-800 max-h-60 overflow-y-auto whitespace-pre-wrap">
              {rawText}
            </div>
          )}
        </div>
      )}

      {/* Submit Verification Button */}
      <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-2">
        <p className="text-xs text-slate-500">
          Once satisfied with all fields, confirm verification to generate simple explanations.
        </p>
        <button
          type="button"
          onClick={handleSaveVerification}
          disabled={savingVerify || verifiedSuccess}
          className={`px-7 py-3 rounded-xl font-bold text-xs sm:text-sm transition-all shadow-md flex items-center gap-2 ${
            verifiedSuccess
              ? 'bg-emerald-600 text-white cursor-default'
              : 'bg-teal-600 hover:bg-teal-700 text-white disabled:opacity-50'
          }`}
        >
          {savingVerify ? (
            'Saving verification...'
          ) : verifiedSuccess ? (
            <>
              <CheckCircle2 className="h-4 w-4" /> Verification Saved & Confirmed
            </>
          ) : (
            <>
              <ShieldCheck className="h-4 w-4" /> Submit Verified Information
            </>
          )}
        </button>
      </div>

      {/* ========================================================================= */}
      {/* PARAMETER MODAL (ADD / EDIT MEDICAL MEASUREMENT MANUALLY) */}
      {/* ========================================================================= */}
      {isParamModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto animate-in fade-in-50">
          <div className="bg-white rounded-3xl max-w-lg w-full p-6 sm:p-7 shadow-2xl space-y-5 border border-slate-200 my-8">
            <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-4">
              <div>
                <span className="text-[10px] font-extrabold uppercase text-teal-700 bg-teal-50 px-2 py-0.5 rounded-md border border-teal-200">
                  {editingParamUniqueId !== null ? 'Manual Correction' : 'Manual Entry'}
                </span>
                <h3 className="text-lg font-black text-slate-900 mt-1">
                  {editingParamUniqueId !== null ? '✏️ Correct Medical Parameter' : '➕ Add Medical Parameter Manually'}
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Enter or adjust test values from your printed laboratory report.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setIsParamModalOpen(false)}
                className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-xl"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Quick Test Presets (Click to autofill) */}
            <div className="space-y-1.5">
              <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">
                Quick Test Presets (Click to autofill name, unit & range):
              </span>
              <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto p-1 bg-slate-50 rounded-xl border border-slate-200">
                {COMMON_TEST_PRESETS.map((p, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => handleApplyPreset(p)}
                    className="text-[11px] font-semibold bg-white hover:bg-teal-50 hover:text-teal-800 hover:border-teal-300 text-slate-700 px-2.5 py-1 rounded-lg border border-slate-200 transition-colors shadow-2xs"
                  >
                    + {p.name}
                  </button>
                ))}
              </div>
            </div>

            <form onSubmit={handleSaveParamModal} className="space-y-4">
              {/* Test Name */}
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Test Parameter Name <span className="text-rose-500">*</span>
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Hemoglobin, Serum Creatinine, Fasting Blood Sugar"
                  value={paramForm.test_name}
                  onChange={(e) => setParamForm({ ...paramForm, test_name: e.target.value })}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                />
              </div>

              {/* Observed Value & Unit */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Observed Result Value <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. 14.5, 110, 0.9"
                    value={paramForm.result_value}
                    onChange={(e) => handleParamFormChange('result_value', e.target.value)}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 font-mono font-bold focus:outline-none focus:ring-2 focus:ring-teal-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Measurement Unit
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. g/dL, mg/dL, mmol/L"
                    value={paramForm.unit}
                    onChange={(e) => setParamForm({ ...paramForm, unit: e.target.value })}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                  />
                </div>
              </div>

              {/* Reference Range */}
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Laboratory Reference Range (Report Normal Bounds)
                </label>
                <input
                  type="text"
                  placeholder="e.g. 13.0 - 17.0, 70 - 100, < 140"
                  value={paramForm.reference_range}
                  onChange={(e) => handleParamFormChange('reference_range', e.target.value)}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 font-mono focus:outline-none focus:ring-2 focus:ring-teal-500"
                />
                <span className="text-[10px] text-slate-400 mt-1 block">
                  Status and severity will be automatically suggested when you enter range bounds.
                </span>
              </div>

              {/* Status & Severity Selection */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Evaluation Status
                  </label>
                  <select
                    value={paramForm.status}
                    onChange={(e) => setParamForm({ ...paramForm, status: e.target.value })}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3 py-2.5 text-xs sm:text-sm text-slate-900 font-medium focus:outline-none focus:ring-2 focus:ring-teal-500"
                  >
                    <option value="normal">✓ Normal (Within Range)</option>
                    <option value="high">⚠ High (Above Range)</option>
                    <option value="low">⚠ Low (Below Range)</option>
                    <option value="unknown">? Inconclusive / Unspecified</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Severity Level
                  </label>
                  <select
                    value={paramForm.severity}
                    onChange={(e) => setParamForm({ ...paramForm, severity: e.target.value })}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3 py-2.5 text-xs sm:text-sm text-slate-900 font-medium focus:outline-none focus:ring-2 focus:ring-teal-500"
                  >
                    <option value="Normal">Normal</option>
                    <option value="Mildly Outside Range">Mildly Outside</option>
                    <option value="Significantly Outside Range">Significantly Outside</option>
                  </select>
                </div>
              </div>

              {/* Notes */}
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Doctor / User Clinical Note (Optional)
                </label>
                <input
                  type="text"
                  placeholder="e.g. Manually verified from printed lab report"
                  value={paramForm.notes}
                  onChange={(e) => setParamForm({ ...paramForm, notes: e.target.value })}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                />
              </div>

              {/* Modal Buttons */}
              <div className="pt-3 border-t border-slate-100 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setIsParamModalOpen(false)}
                  className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-6 py-2.5 bg-teal-600 hover:bg-teal-700 text-white rounded-xl text-xs sm:text-sm font-bold shadow-md transition-colors flex items-center gap-1.5"
                >
                  <Check className="h-4 w-4" />
                  <span>{editingParamUniqueId !== null ? 'Save Corrections' : 'Add to Report'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* MEDICATION MODAL (ADD / EDIT PRESCRIPTION DRUG MANUALLY) */}
      {/* ========================================================================= */}
      {isMedModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4 overflow-y-auto animate-in fade-in-50">
          <div className="bg-white rounded-3xl max-w-lg w-full p-6 sm:p-7 shadow-2xl space-y-5 border border-slate-200 my-8">
            <div className="flex items-start justify-between gap-3 border-b border-slate-100 pb-4">
              <div>
                <span className="text-[10px] font-extrabold uppercase text-teal-700 bg-teal-50 px-2 py-0.5 rounded-md border border-teal-200">
                  Prescription Order
                </span>
                <h3 className="text-lg font-black text-slate-900 mt-1">
                  {editingMedUniqueId !== null ? '✏️ Edit Prescribed Medication' : '➕ Add Prescribed Medication'}
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Type or adjust medicine details as prescribed by your doctor.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setIsMedModalOpen(false)}
                className="p-1.5 text-slate-400 hover:text-slate-700 hover:bg-slate-100 rounded-xl"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <form onSubmit={handleSaveMedModal} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Medicine Name <span className="text-rose-500">*</span>
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Paracetamol, Metformin, Amoxicillin"
                  value={medForm.medicine_name}
                  onChange={(e) => setMedForm({ ...medForm, medicine_name: e.target.value })}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Dosage / Strength
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. 500 mg, 10 mg"
                    value={medForm.dosage}
                    onChange={(e) => setMedForm({ ...medForm, dosage: e.target.value })}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Frequency
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. 1-0-1, OD, Once daily"
                    value={medForm.frequency}
                    onChange={(e) => setMedForm({ ...medForm, frequency: e.target.value })}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Duration
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. 5 days, 1 month"
                    value={medForm.duration}
                    onChange={(e) => setMedForm({ ...medForm, duration: e.target.value })}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-slate-700 mb-1">
                    Intake Instructions
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. After meals, with water"
                    value={medForm.instructions}
                    onChange={(e) => setMedForm({ ...medForm, instructions: e.target.value })}
                    className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2.5 text-xs sm:text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Precaution / Warning (Optional)
                </label>
                <input
                  type="text"
                  placeholder="e.g. Do not take on an empty stomach"
                  value={medForm.warning}
                  onChange={(e) => setMedForm({ ...medForm, warning: e.target.value })}
                  className="w-full bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-teal-500"
                />
              </div>

              <div className="pt-3 border-t border-slate-100 flex items-center justify-end gap-3">
                <button
                  type="button"
                  onClick={() => setIsMedModalOpen(false)}
                  className="px-4 py-2.5 rounded-xl border border-slate-200 text-xs font-semibold text-slate-600 hover:bg-slate-50 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-6 py-2.5 bg-teal-600 hover:bg-teal-700 text-white rounded-xl text-xs sm:text-sm font-bold shadow-md transition-colors flex items-center gap-1.5"
                >
                  <Check className="h-4 w-4" />
                  <span>{editingMedUniqueId !== null ? 'Save Changes' : 'Add Medication'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
