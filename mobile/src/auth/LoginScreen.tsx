import { useState } from "react";
import { ActivityIndicator } from "react-native";
import { Body, Button, ErrorText, Field, Screen, Title } from "../ui";
import { useAuth } from "./AuthProvider";
import { describeAuthFailure } from "./messages";

export function LoginScreen({ notice }: { notice?: "expired" | "deleted" }) {
  const { signIn } = useAuth();
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (busy) return;
    if (name.trim() === "" || password === "") {
      setError("Bitte Name und Passwort eingeben.");
      return;
    }
    setError(null);
    setBusy(true);
    const failure = await signIn(name.trim(), password);
    setBusy(false);
    if (failure !== null) {
      setPassword("");
      setError(describeAuthFailure(failure));
    }
  }

  return (
    <Screen>
      <Title>Anmelden</Title>
      {notice === "expired" && (
        <Body>Deine Sitzung ist abgelaufen. Bitte melde dich neu an.</Body>
      )}
      {notice === "deleted" && <Body>Dein Konto wurde gelöscht.</Body>}
      <Field
        label="Name"
        value={name}
        onChangeText={setName}
        textContentType="username"
        autoComplete="username"
        editable={!busy}
      />
      <Field
        label="Passwort"
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        textContentType="password"
        autoComplete="current-password"
        editable={!busy}
        onSubmitEditing={() => void submit()}
      />
      {error !== null && <ErrorText>{error}</ErrorText>}
      {busy ? (
        <ActivityIndicator accessibilityLabel="Anmeldung läuft" />
      ) : (
        <Button label="Anmelden" onPress={() => void submit()} />
      )}
    </Screen>
  );
}
