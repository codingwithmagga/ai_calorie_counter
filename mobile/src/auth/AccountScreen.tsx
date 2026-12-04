import { useState } from "react";
import { ActivityIndicator } from "react-native";
import { Body, Button, ErrorText, Field, Screen, Title } from "../ui";
import { useAuth } from "./AuthProvider";
import { describeAuthFailure } from "./messages";

export function AccountScreen() {
  const { state, signOut, deleteAccount } = useAuth();
  const [confirming, setConfirming] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (state.status !== "signedIn") {
    return (
      <Screen>
        <Body>Du bist nicht angemeldet.</Body>
      </Screen>
    );
  }

  async function confirmDelete() {
    if (busy) return;
    if (password === "") {
      setError("Bitte gib dein Passwort ein.");
      return;
    }
    setError(null);
    setBusy(true);
    const failure = await deleteAccount(password);
    setBusy(false);
    if (failure !== null) {
      setPassword("");
      setError(describeAuthFailure(failure));
    }
  }

  return (
    <Screen>
      <Title>Konto</Title>
      <Body>Angemeldet als {state.user.login_name}</Body>
      <Button label="Abmelden" onPress={() => void signOut()} />
      {!confirming ? (
        <Button label="Konto löschen ..." onPress={() => setConfirming(true)} />
      ) : (
        <>
          <Body>
            Das Konto und alle zugehörigen Daten werden gelöscht. Das kann nicht
            rückgängig gemacht werden. Gib zur Bestätigung dein Passwort ein.
          </Body>
          <Field
            label="Passwort"
            value={password}
            onChangeText={setPassword}
            secureTextEntry
            editable={!busy}
          />
          {error !== null && <ErrorText>{error}</ErrorText>}
          {busy ? (
            <ActivityIndicator accessibilityLabel="Löschen läuft" />
          ) : (
            <>
              <Button
                label="Konto endgültig löschen"
                onPress={() => void confirmDelete()}
              />
              <Button
                label="Abbrechen"
                onPress={() => {
                  setConfirming(false);
                  setPassword("");
                  setError(null);
                }}
              />
            </>
          )}
        </>
      )}
    </Screen>
  );
}
