import { ActivityIndicator } from "react-native";
import { Body, Button, Screen, Title } from "../ui";
import { describeAuthFailure } from "./messages";
import { useAuth } from "./AuthProvider";
import { LoginScreen } from "./LoginScreen";

/** Shows the sign-in flow until there is a valid session, then `children`. */
export function AuthGate({
  children,
}: {
  children: (user: string) => React.ReactNode;
}) {
  const { state, retry } = useAuth();
  switch (state.status) {
    case "restoring":
      return (
        <Screen>
          <ActivityIndicator accessibilityLabel="Anmeldung wird geprüft" />
        </Screen>
      );
    case "unreachable":
      return (
        <Screen>
          <Title>Anmeldung nicht prüfbar</Title>
          <Body>{describeAuthFailure(state.failure)}</Body>
          <Button label="Erneut versuchen" onPress={retry} />
        </Screen>
      );
    case "signedOut":
      return <LoginScreen notice={state.notice} />;
    case "signedIn":
      return <>{children(state.user.login_name)}</>;
  }
}
