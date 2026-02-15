interface User {
  username: string;
  role?: string;
}

/**
 * Checks if the current user is the root/developer user
 * @param user - User object from auth context
 * @returns true if user is root (developer)
 */
export const isDeveloper = (user: User | null): boolean => {
  return user?.username === "root";
};

/**
 * Checks if the current user is an admin (but not root)
 * @param user - User object from auth context
 * @returns true if user is admin but not root
 */
export const isAdmin = (user: User | null): boolean => {
  return user?.username !== "root" && user?.role?.toLowerCase() === "admin";
};

