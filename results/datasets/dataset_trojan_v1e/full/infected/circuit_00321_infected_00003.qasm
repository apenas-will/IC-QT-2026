OPENQASM 2.0;
include "qelib1.inc";
qreg q[5];
ccx q[2],q[1],q[0];
u(pi,pi/2,pi/2) q[2];
cx q[4],q[0];
cx q[0],q[4];
