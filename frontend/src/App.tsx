import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';
import LoginPage from './pages/LoginPage';
import AdminDashboard from './pages/admin/AdminDashboard';
import CustomerDashboard from './pages/customer/CustomerDashboard';
import MFASetup from './pages/auth/MFASetup';
import MFAVerify from './pages/auth/MFAVerify';
import { UploadProgressProvider } from './contexts/UploadProgressContext';
import { BackupImportProvider } from './contexts/BackupImportContext';
import { SnapshotProgressProvider } from './contexts/SnapshotProgressContext';
import ProtectedRoute from './components/ProtectedRoute';

function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/auth/mfa-setup" element={<MFASetup />} />
      <Route path="/auth/mfa-verify" element={<MFAVerify />} />
      <Route 
        path="/admin/*" 
        element={
          <ProtectedRoute requiredRole="admin">
          <UploadProgressProvider>
          <BackupImportProvider>
          <SnapshotProgressProvider>
            <AdminDashboard />
          </SnapshotProgressProvider>
          </BackupImportProvider>
          </UploadProgressProvider>
          </ProtectedRoute>
        } 
      />
      <Route 
        path="/customer/*" 
        element={
          <ProtectedRoute requiredRole="customer">
          <UploadProgressProvider>
            <CustomerDashboard />
          </UploadProgressProvider>
          </ProtectedRoute>
        } 
      />
      <Route path="/" element={<Navigate to="/login" replace />} />
    </Routes>
  );
}

export default App;
